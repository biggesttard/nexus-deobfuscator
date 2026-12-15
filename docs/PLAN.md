# NexusServices Lua/Luau deobfuscator

## Objective

Implement a Python deobfuscator for the supplied NexusServices wrapper family. Recover executable Lua/Luau semantics rather than merely decoding strings. Original formatting and erased identifier names are not generally recoverable. Unsupported constructs must be reported, not silently discarded. `decompile` now emits Lua functions with static instruction edges rather than a runtime bytecode dispatcher; readable control-flow recovery and differential equivalence remain open.

The initial fixtures are `samples/sample.lua`, `samples/sample 2.lua`, and `samples/sample 3.lua` (151–467 KB). Inspection shows three encoded payload strings per wrapper, custom base-85 alphabets, Zstandard decompression, arithmetic byte transforms, permutation, checked binary sections, recursive prototypes, and a stack VM with randomized dispatch parameters.

## 1. Project structure

Create `nexus_deobfuscator` with modules for CLI, lexing/parsing, normalization and extraction, payload transforms, container parsing, bytecode/opcode semantics, IR/lifting, decompilation/printing, validation, and tests. Split helpers by responsibility as the implementation grows.

## 2. Input analysis and normalization

- Tokenize Lua/Luau strings, comments, numeric literals, identifiers, operators, and delimiters without modifying string bytes.
- Parse the wrapper and identify payloads, alphabets, wrapper arguments, constants, signatures, checksums, and dispatch function structurally.
- Normalize numeric literals and retain source offsets for diagnostics.
- Extract per-build constants; do not hardcode fixture names or keys.
- Produce an inspection report with source hash and recovered metadata.

## 3. Static payload decoder

Follow the wrapper's actual order: custom-alphabet base-85 and length header; Zstandard; arithmetic PRNG byte transforms; expected length; index permutation; environment-derived seed; stream subtraction; additional byte transforms; integrity checks and container signature.

Implement explicit unsigned 32-bit arithmetic and compatible Lua numeric behavior. Treat stages as independently testable operations. Replace Roblox EncodingService with Python Zstandard. Validate lengths, signatures, and checksums; preserve intermediate hashes. Never execute the supplied program to decode it.

## 4. Container parser

- Bounded cursor, varints, strings, and section parsing.
- Section tag recovery, decryption, and checksum verification.
- Flags, parameters, constant records, instruction triples, guards, and nested prototypes.
- Typed models, nesting/count/length limits, strict truncation diagnostics.

## 5. VM instruction set

Recover opcode dispatch transforms and handler semantics from each wrapper. Record raw opcode, canonical operation, operands, stack effects, and control-flow behavior. Cover constants, arithmetic, comparisons, Boolean operations, tables, assignments, globals/locals/upvalues, closures, call variants, tuple adjustment, varargs, jumps, scopes, and iterators. Derive identifiers rather than assuming stable numeric mappings.

## 6. VM emulator

Implement a bounded reference interpreter with Lua values, nil-preserving tuples, tables, cells/scopes, closures, call frames, varargs, stack modes, iterator state, and error propagation. Default to no host I/O or Roblox execution. Use explicit host bindings for tests. Provide trace records containing prototype, PC, opcode, operand, stack effects, and successor.

## 7. Intermediate representation

Lift instructions to an explicit IR before printing. Represent basic blocks, CFG edges, temporaries, constants, calls, table operations, closures, branches, loops, and returns. Preserve unknown operations and provenance. Track stack/value flow and diagnose inconsistent merges.

## 8. Devirtualization and cleanup

Resolve constants and remove proven dispatcher scaffolding. Normalize stack modes, propagate values, fold pure constants, remove only proven dead branches, recover scopes and functions, and reconstruct structured conditionals and loops where supported. Preserve uncertain effects and evaluation order.

## 9. Lua/Luau output

Produce readable source with locals, nested functions, tables, varargs, multiple returns, and method calls when provable. Use stable generated identifiers and optional PC annotations. Provide a semantics-preserving low-level fallback for unstructured regions, clearly distinguish it from structured decompilation, and fail explicitly for unknown semantics. Support readable/annotated output, IR, and disassembly.

## 10. Validation

- Decoder: extraction, lengths, hashes, signatures, checksums.
- Parser: valid/truncated varints, section ordering, recursive prototypes, constants, instruction bounds.
- VM: synthetic arithmetic, branches, tables, closures, recursion, calls, varargs, nil-containing returns, iterators.
- Decompiler: parse output; differential behavior against reference interpreter/native Lua where available; control-flow and effects tests.
- Regression: all three real fixtures, corruption tests, resource limits, and CLI subprocess tests.
- Do not claim equivalence based on syntax checks alone. Additional original/obfuscated fixture pairs are needed to establish broad language coverage.

## 11. CLI

Provide `inspect`, `decode`, `disassemble`, `emulate`, and `decompile`, with explicit output paths, optional intermediate dumps/IR, traces, PC annotations, and strict validation. Example: `python -m nexus_deobfuscator decompile samples/sample.lua -o recovered.luau`.

## 12. Milestones and acceptance

1. Inspector: tokenizer, structural extraction, metadata.
2. Decoder: alphabet, Zstandard, transforms, permutation, integrity.
3. Container: checked sections, constants, nested prototypes.
4. Disassembler: derived opcodes and operands.
5. Emulator: bounded execution and traces.
6. IR: blocks, CFG, stack/value analysis.
7. Decompiler: source generation and supported structured recovery.
8. Regression/package: fixtures, malformed input, CLI, documentation.

## Current implementation status (2026-12-15)

- Complete: static AST extraction, payload decoding, per-stage hashes, bounded container reader, checksums/instruction guards, recursive prototype models, text/JSON disassembly, preliminary IR, CLI `inspect`/`decode`/`disassemble`/`decompile`/`verify`/`ir`, and `python -m nexus_deobfuscator`.
- Structured decompilation (`decompiler.py`, `flow.py`, `tree.py`): `decompile` now emits readable source by default. Pipeline: constant-branch folding of opaque predicates, basic blocks, dominators, natural loops (irreducible flow is rejected explicitly), post-dominator-based `if`/`elseif`/`else`, `while`/`repeat`/numeric `for`/generic `for`, `break`/`continue`, short-circuit `and`/`or` value recovery, compound conditions, symbolic stack execution with junk-pattern elimination, VM scope keys mapped to lexical `local`s (scope chains are checked consistent at every join, each child prototype has exactly one creation site), multi-assignment, method calls, closures as `local function`/`function a.b()`, and generated names with hints (`GetService`/`FindFirstChild` arguments, `.new(...)`, index keys, `ipairs`/`pairs`, localized builtins keep their own name, e.g. `local type = type`). A lexical-visibility check rejects any output whose variables would not resolve.
- Dialects: `--dialect luau` (default; `continue`) or `--dialect lua` (5.2+; `continue` lowered to `goto` + label). If structuring fails, `decompile` falls back to the literal translation with a stderr note; `--strict` makes that an error. `--low-level` writes the literal per-instruction translation, `--fallback` the annotated listing.
- Differential validation (`verifier.py`, `verify` subcommand): the literal translation and the structured output both run in Lua 5.4 against a recording proxy environment (globals, indexing, calls, arithmetic, comparisons, callbacks), with an instruction budget, two random seeds, and the `LOT_DEV` flag on/off; event logs must match. All three fixtures match in all 4 configurations. The obfuscated wrapper itself is never executed.
- Literal translation fixes found by the differential checker: nested closures referenced undefined `__proto_X` names (now `__proto__X`), closures captured the scope variable rather than the scope at creation time, and VM closures returned their internal pack table instead of their values (so e.g. `local t = f(x)` received `{t}`). The synthetic closure test was corrected accordingly.
- Generated artifacts: `examples/*.luau` are the structured Luau outputs for the three fixtures (variant 0). All fixture outputs compile with Lua `load()` and contain no `goto`/`continue`.
- Decoy payload copies (`variant.py`): only one of the three payload copies is genuine. The other two decode and validate fully but carry sabotaged string constants (`"Hvmanoid"`, `"RunSerwice"`, `" Instance"`, `"DataMode"`). The wrapper selects a copy from a hash of 12 environment probes; this is evaluated statically (every probe holds in an unmodified environment) and used as the default `--variant`. The genuine copies are 1, 2 and 1 for the three fixtures, matching the copies with intact strings.
- Module names describe pipeline roles (`wrapper`, `variant`, `decoder`, `container`, `handlers`, `stack`, `flow`, `decompiler`, `verifier`, and the `translator`/`valueflow`/`lifter` reference translator); each module opens with a header describing its stage, inputs and outputs.
- Fixture result: all three variants of each of the three supplied wrappers strictly validate. The first two use Lua arithmetic for the post-transform position expression. `sample 3.lua` needs a producer-compatibility numeric mode (signed 32-bit product plus truncating remainder); auto-selection is accepted only when strict section checksums, framing, and instruction guards pass. The wrapper's rolling checksum remains diagnostic and is not the acceptance gate.
- Count result: `sample.lua` = 19 prototypes / 1,793 instructions; `sample 2.lua` = 18 / 1,835; `sample 3.lua` = 34 / 6,792, in every variant.
- Partial: handler classification remains AST-derived, not a verified semantic specification. The differential harness compares two translations of the same decoded bytecode against a proxy environment, so it validates structuring, not handler semantics, and only covers paths the proxies drive. No Luau binary was available, so the Luau dialect is checked structurally; the Lua dialect is compiled and executed.
- Salvage: the opt-in checksum salvage mode still cannot recover sample 3 variants 0 and 2 because section framing/tags do not parse under the salvage path. Variant 1 can produce partial data, but it is not a successful full recovery. Strict mode remains the reliable path for supplied fixtures after auto-detected transform compatibility.

Output is a reconstruction, not the original text: local names, comments and formatting were erased by the obfuscator. Most of each fixture is the obfuscator's own anti-tamper runtime; the user program follows it at the end of the file.
