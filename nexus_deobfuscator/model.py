"""Bytecode model: the data types shared by every recovery stage.

``Instruction`` is one decoded VM instruction: its PC, next-PC link, opcode,
operand and guard, plus the semantics that ``handlers`` attaches
(operation name, stack effect, control flow, branch polarity, operand mode).

``Prototype`` is one VM function: its constants, parameters, instructions,
entry PC, section checksums and nested child prototypes.
"""

from dataclasses import dataclass, field


@dataclass
class Instruction:
    pc: int
    next_pc: int
    opcode: int
    operand: int
    raw: tuple[int, int, int]
    guard: int
    operation: str = ''
    dispatch_selector: int | None = None
    operand_mode: str | None = None
    stack_pop: int | None = None
    stack_push: int | None = None
    control_flow: str = 'fallthrough'
    branch_when: str | None = None


@dataclass
class Prototype:
    identifier: str
    seed: int
    flags: int
    opcode_bias: int
    opcode_inverse: int
    opcode_salt: int
    parameters: list
    constants: list
    entry: int
    instructions: list[Instruction]
    children: list['Prototype'] = field(default_factory=list)
    section_checksums: dict[int, dict] = field(default_factory=dict)
    child_errors: list[dict] = field(default_factory=list)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def instructions_recursive(self):
        for prototype in self.walk():
            for instruction in prototype.instructions:
                yield prototype, instruction
