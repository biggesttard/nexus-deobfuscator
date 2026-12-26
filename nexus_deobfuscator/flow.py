"""Control-flow analysis: stage 5 of the deobfuscation pipeline.

Builds the graph the structurer works on:

  * follows the VM's encoded ``next_pc`` links instead of array order,
  * folds the obfuscator's opaque predicates (``PUSH_TRUE; CONDITIONAL_JUMP``,
    literal arithmetic), only when the condition is a literal produced on the
    unique straight-line path into the jump,
  * splits basic blocks and computes dominators (Cooper-Harvey-Kennedy),
  * finds natural loops, their exits and nesting; irreducible flow raises
    ``StructureError`` rather than being forced into a wrong shape.

Input:  a ``Prototype`` with bound semantics.
Output: a ``FlowGraph`` with blocks, dominators and the loop forest.
"""

from dataclasses import dataclass, field

from .errors import RecoveryError

EXIT = -1


class StructureError(RecoveryError):
    """The control flow cannot be expressed with structured Lua statements."""


@dataclass
class Block:
    start: int
    instructions: list
    kind: str                      # 'return', 'goto', 'cond', 'iter'
    targets: list                  # successor block starts (EXIT for function end)
    terminator: object = None      # branch/return instruction, if any
    preds: list = field(default_factory=list)


_CONSTANT_PUSH = {'PUSH_TRUE': True, 'PUSH_FALSE': False, 'PUSH_NIL': None}
_LITERAL_PUSH = set(_CONSTANT_PUSH) | {'LOAD_CONSTANT', 'PUSH_LITERAL'}


def _truthy(value):
    return value is not None and value is not False


class FlowGraph:
    def __init__(self, prototype):
        self.prototype = prototype
        self.count = len(prototype.instructions)
        self.by_pc = {item.pc: item for item in prototype.instructions}
        if prototype.entry not in self.by_pc:
            raise StructureError(f'{prototype.identifier}: entry PC is invalid')
        self.folded = {}
        self.skip = {}
        self._fold_constant_branches()
        self._skip_dead_pushes()
        self.start = self._resolve(prototype.entry)
        self.reachable = self._reachable()
        self._build_blocks()
        self._dominators()
        self._loops()

    # -- instruction level ---------------------------------------------
    def _target(self, pc):
        if pc == self.count:
            return EXIT
        if pc not in self.by_pc:
            raise StructureError(f'{self.prototype.identifier}: control target {pc} is invalid')
        return pc

    def successors(self, pc):
        return [self._resolve(target) for target in self._raw_successors(pc)]

    def _raw_successors(self, pc):
        item = self.by_pc[pc]
        if item.control_flow in {'return', 'guard-return'} or item.operation.startswith('RETURN'):
            return []
        if pc in self.folded:
            return [self.folded[pc]]
        if item.operation == 'JUMP':
            return [self._target(item.operand)]
        if item.control_flow in {'conditional-branch', 'iterator-branch'}:
            return [self._target(item.operand), self._target(item.next_pc)]
        return [self._target(item.next_pc)]

    def _resolve(self, pc):
        """Follow ``skip`` past push-then-pop junk to the next real instruction."""
        seen = set()
        while pc in self.skip:
            if pc in seen:
                raise StructureError(f'{self.prototype.identifier}: junk instructions form a cycle')
            seen.add(pc)
            pc = self.skip[pc]
        return pc

    def _skip_dead_pushes(self):
        """Skip literal pushes consumed by POP or an already folded conditional.

        The obfuscator inserts these anywhere, including in front of a generic-for
        ``ITERATOR_NEXT``, where they would otherwise hide the loop header. The pair
        is skipped only when the consumer has no other predecessor, so it is stack-neutral
        on every path.
        """
        preds = {}
        for pc in self.by_pc:
            for target in self._raw_successors(pc):
                preds.setdefault(target, []).append(pc)
        for pc, item in self.by_pc.items():
            if item.operation not in _LITERAL_PUSH or pc in self.folded:
                continue
            if item.control_flow != 'fallthrough':
                continue
            following = self._raw_successors(pc)
            if len(following) != 1 or following[0] == EXIT:
                continue
            pop = self.by_pc[following[0]]
            if preds.get(pop.pc) != [pc]:
                continue
            if pop.operation != 'POP' and pop.pc not in self.folded:
                continue
            after = self._raw_successors(pop.pc)
            if len(after) == 1:
                self.skip[pc] = after[0]

    def _instruction_preds(self, pcs):
        preds = {pc: [] for pc in pcs}
        for pc in pcs:
            for target in self.successors(pc):
                if target in preds:
                    preds[target].append(pc)
        return preds

    def _constant_top(self, pc, preds, depth=0):
        """Literal value on top of the stack before instruction ``pc``."""
        if depth > 16 or len(preds.get(pc, ())) != 1:
            return False, None
        previous = self.by_pc[preds[pc][0]]
        if previous.operation == 'JUMP' or previous.pc in self.folded:
            if previous.pc in self.folded:
                return False, None
            return self._constant_top(previous.pc, preds, depth + 1)
        if previous.operation in _CONSTANT_PUSH:
            return True, _CONSTANT_PUSH[previous.operation]
        if previous.operation in {'LOAD_CONSTANT', 'PUSH_LITERAL'}:
            constants = self.prototype.constants
            if 0 <= previous.operand < len(constants):
                return True, constants[previous.operand]
            return False, None
        if previous.operation == 'NOT':
            known, value = self._constant_top(previous.pc, preds, depth + 1)
            return (True, not _truthy(value)) if known else (False, None)
        return False, None

    def _fold_constant_branches(self):
        changed = True
        while changed:
            changed = False
            preds = self._instruction_preds(self.by_pc)
            for pc, item in self.by_pc.items():
                if item.operation != 'CONDITIONAL_JUMP' or pc in self.folded:
                    continue
                taken, fall = self._target(item.operand), self._target(item.next_pc)
                if taken == fall:
                    self.folded[pc] = taken
                    changed = True
                    continue
                known, value = self._constant_top(pc, preds)
                if not known:
                    continue
                when = item.branch_when
                if when == 'true':
                    jump = _truthy(value)
                elif when == 'false':
                    jump = not _truthy(value)
                elif when == 'nil':
                    jump = value is None
                elif when == 'not-nil':
                    jump = value is not None
                else:
                    continue
                self.folded[pc] = taken if jump else fall
                changed = True

    def _reachable(self):
        seen = set()
        pending = [self.start]
        while pending:
            pc = pending.pop()
            if pc in seen or pc == EXIT:
                continue
            seen.add(pc)
            pending.extend(self.successors(pc))
        return seen

    # -- blocks ---------------------------------------------------------
    def _is_branch(self, pc):
        item = self.by_pc[pc]
        return pc not in self.folded and item.control_flow in {'conditional-branch', 'iterator-branch'}

    def _build_blocks(self):
        preds = self._instruction_preds(self.reachable)
        leaders = {self.start}
        for pc in self.reachable:
            incoming = preds[pc]
            if len(incoming) != 1 or self._is_branch(incoming[0]):
                leaders.add(pc)
            if self.by_pc[pc].operation == 'ITERATOR_NEXT':
                leaders.add(pc)
        self.blocks = {}
        for leader in leaders:
            items = []
            pc = leader
            while True:
                item = self.by_pc[pc]
                items.append(item)
                successors = self.successors(pc)
                if not successors:
                    block = Block(leader, items, 'return', [], item)
                    break
                if self._is_branch(pc):
                    kind = 'iter' if item.operation == 'ITERATOR_NEXT' else 'cond'
                    block = Block(leader, items, kind, successors, item)
                    break
                target = successors[0]
                if target == EXIT or target in leaders:
                    block = Block(leader, items, 'goto', [target])
                    break
                pc = target
            self.blocks[leader] = block
        for block in self.blocks.values():
            for target in block.targets:
                if target != EXIT:
                    self.blocks[target].preds.append(block.start)
        self.entry = self.start

    def succ(self, node):
        return [target for target in self.blocks[node].targets]

    # -- dominators -----------------------------------------------------
    def _rpo(self):
        order, seen = [], set()

        def visit(node):
            stack = [(node, iter(self.succ(node)))]
            seen.add(node)
            while stack:
                current, children = stack[-1]
                advanced = False
                for child in children:
                    if child != EXIT and child not in seen:
                        seen.add(child)
                        stack.append((child, iter(self.succ(child))))
                        advanced = True
                        break
                if not advanced:
                    stack.pop()
                    order.append(current)

        visit(self.entry)
        order.reverse()
        return order

    def _dominators(self):
        order = self._rpo()
        self.rpo = order
        index = {node: position for position, node in enumerate(order)}
        idom = {self.entry: self.entry}

        def intersect(left, right):
            while left != right:
                while index[left] > index[right]:
                    left = idom[left]
                while index[right] > index[left]:
                    right = idom[right]
            return left

        changed = True
        while changed:
            changed = False
            for node in order[1:]:
                processed = [pred for pred in self.blocks[node].preds if pred in idom]
                if not processed:
                    continue
                new = processed[0]
                for pred in processed[1:]:
                    new = intersect(pred, new)
                if idom.get(node) != new:
                    idom[node] = new
                    changed = True
        self.idom = idom
        self.rpo_index = index

    def dominates(self, dominator, node):
        while True:
            if node == dominator:
                return True
            parent = self.idom.get(node)
            if parent is None or parent == node:
                return False
            node = parent

    # -- loops ----------------------------------------------------------
    def _loops(self):
        back_edges = {}
        for node in self.blocks:
            for target in self.succ(node):
                if target == EXIT:
                    continue
                if self.dominates(target, node):
                    back_edges.setdefault(target, []).append(node)
                elif self.rpo_index[target] <= self.rpo_index[node]:
                    raise StructureError(
                        f'{self.prototype.identifier}: irreducible control flow at block {target}')
        loops = {}
        for header, sources in back_edges.items():
            body = {header}
            pending = [source for source in sources]
            while pending:
                node = pending.pop()
                if node in body:
                    continue
                body.add(node)
                pending.extend(self.blocks[node].preds)
            loops[header] = Loop(header, body, sources)
        ordered = sorted(loops.values(), key=lambda loop: len(loop.body))
        for loop in ordered:
            parents = [other for other in ordered
                       if other is not loop and loop.header in other.body
                       and len(other.body) > len(loop.body)]
            loop.parent = min(parents, key=lambda other: len(other.body)) if parents else None
        # Absorb single-entry regions that only return (e.g. ``if x then return end``)
        for loop in ordered:
            self._absorb_return_regions(loop)
            self._absorb_break_regions(loop, ordered)
        for loop in ordered:
            exits = {target for node in loop.body for target in self.succ(node)
                     if target != EXIT and target not in loop.body}
            if len(exits) > 1:
                raise StructureError(
                    f'{self.prototype.identifier}: loop at block {loop.header} has exits {sorted(exits)}')
            loop.follow = next(iter(exits)) if exits else None
        self.loops = loops
        self.loop_of = {}
        for loop in sorted(ordered, key=lambda item: -len(item.body)):
            for node in loop.body:
                self.loop_of[node] = loop

    def _closed_region(self, start, body, stop=None):
        region, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node in region or node == EXIT or node == stop:
                continue
            if node in body or not self.dominates(start, node):
                return None
            region.add(node)
            pending.extend(self.succ(node))
        return region

    def _absorb_return_regions(self, loop):
        exits = sorted({target for node in loop.body for target in self.succ(node)
                        if target != EXIT and target not in loop.body})
        if len(exits) <= 1:
            return
        closed = {}
        for target in exits:
            if all(pred in loop.body for pred in self.blocks[target].preds):
                region = self._closed_region(target, loop.body)
                if region is not None:
                    closed[target] = region
        open_exits = [target for target in exits if target not in closed]
        if len(open_exits) > 1:
            return
        if not open_exits:
            # Keep the header's own exit (if any) as the follow block.
            header_exits = [target for target in self.succ(loop.header) if target in closed]
            keep = header_exits[0] if header_exits else exits[0]
            closed.pop(keep, None)
        current = loop
        while current is not None:
            for region in closed.values():
                current.body |= region
            current = current.parent

    def _absorb_break_regions(self, loop, loops):
        """Absorb code that runs just before a ``break``.

        ``if found then work() break end`` leaves the loop at ``work()``, which then
        joins the normal exit. Pick the join as the follow block when every other
        exit is a single-entry region that only returns or reaches that join.
        """
        exits = sorted({target for node in loop.body for target in self.succ(node)
                        if target != EXIT and target not in loop.body})
        if len(exits) <= 1:
            return
        header = self.blocks[loop.header]
        if header.kind == 'iter':
            # Exhausting a generic for always continues at its follow block.
            candidates = [header.targets[0]]
        else:
            shared = set.intersection(*(self._reachable_outside(x, loop.body) for x in exits))
            candidates = sorted(shared, key=self.rpo_index.get)
        for follow in candidates:
            regions = [self._closed_region(x, loop.body, follow) for x in exits if x != follow]
            if follow in loop.body or any(region is None for region in regions):
                continue
            absorbed = set().union(*regions)
            for inner in loops:
                if inner.header in absorbed and inner.parent is loop.parent:
                    inner.parent = loop
            current = loop
            while current is not None:
                current.body |= absorbed
                current = current.parent
            return

    def _reachable_outside(self, start, body):
        seen, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node in seen or node == EXIT or node in body:
                continue
            seen.add(node)
            pending.extend(self.succ(node))
        return seen


@dataclass(eq=False)
class Loop:
    header: int
    body: set
    latches: list
    parent: 'Loop' = None
    follow: int = None
