<div align="center">

# NexusServices Deobfuscator

**Static deobfuscator and decompiler for Lua/Luau scripts protected by NexusServices**

[![Tests](https://github.com/biggesttard/nexus-deobfuscator/actions/workflows/tests.yml/badge.svg)](https://github.com/biggesttard/nexus-deobfuscator/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<img src="docs/images/update.gif" width="360" alt="Update meme with a green arrow and the caption Updated in 1.3 seconds">

[Demo](#demo) · [v4.3 Examples](#nexusservices-v43) · [How It Works](#how-it-works) · [Quick Start](#quick-start) · [CLI Reference](#cli-reference) · [Library](#library) · [Limitations](#limitations)

</div>

---

A static deobfuscator for Lua protected by **NexusServices** (obfuscating.lol), the stack-VM obfuscator used to lock down Roblox scripts. It parses the wrapper, decodes the payload, and recovers the randomised VM's handler table. It then rebuilds the bytecode and decompiles it back to structured Lua you can actually read, edit, and search.

- **Static recovery.** Decoding and decompilation never execute the input. The optional `verify` command runs generated Lua.
- **Verified.** A differential checker runs the recovered source against a literal translation of the bytecode in real Lua and compares recorded events and return values.
- **Readable output.** Real `if`/`while`/`for` structure, `local`s, method calls, closures, and context-aware variable names. No `goto` soup.

---

## Demo

**Input:** a 467 KB protected script. Three encoded payload copies, a randomised VM, and an environment fingerprint that picks which copy to run:

```lua
-- this was generated using NexusServices at https://obfuscating.lol
return(function(aw,ax,az,ay,...)local aq={n=select("#",...),...}local eq,h h=function()
local l=aw local q=ax local av=az local ci=ay local ew={"zzG^g[mm.e8aKt!!s|xkH!8y:ws...",
-- 3 × 140 KB payload strings, 76 randomised VM handlers ...
```

**Running the deobfuscator:**

```
$ nexus-deobfuscator decompile "samples/sample 3.lua" -o fly.luau
$ nexus-deobfuscator verify "samples/sample 3.lua"
seed=1 dev_flag=true prefix-match (reference budget exhausted) events=13688
seed=1 dev_flag=false prefix-match (reference budget exhausted) events=6
seed=2 dev_flag=true prefix-match (reference budget exhausted) events=13688
seed=2 dev_flag=false prefix-match (reference budget exhausted) events=6
```

Event counts can vary with the Lua runtime and instruction budget.

**Recovered output:** readable Roblox Luau, 467 KB down to 24 KB:

```lua
game:GetService("StarterGui"):SetCore("SendNotification", {
    Title = "FLY GUI V3",
    Text = "BY XNEO",
    Icon = "rbxthumb://type=Asset&id=5107182114&w=150&h=150"
})
Duration = 5
frame.Active = true
frame.Draggable = true
onofButton.MouseButton1Down:connect(function()
    if nowe ~= true then
        nowe = true
        for i4 = 1, speeds do
            spawn(function()
                local Heartbeat = game:GetService("RunService").Heartbeat
                tpwalking = true
                local Character2 = game.Players.LocalPlayer.Character
                local Humanoid2 = Character2 and Character2:FindFirstChildWhichIsA("Humanoid")
                while tpwalking and Heartbeat:Wait() and Character2 and Humanoid2 and Humanoid2.Parent do
                    if Humanoid2.MoveDirection.Magnitude > 0 then
                        Character2:TranslateBy(Humanoid2.MoveDirection)
                    end
                end
            end)
        end
        -- ...
```

(`Duration = 5` outside the table is a bug in the original script, reproduced faithfully.)

The [outputs directory](outputs) contains the recovered Luau for all samples.

### NexusServices v4.3

The decompiler supports both direct operators and VM handlers that call numbered entries in operator tables. It reads the operator definitions from each wrapper, so the slot numbers can vary. Stack helpers can use extra parameters as temporary variables.

Both v4.3 examples use a table factory with six uncompressed payload copies. The parser handles local variables annotated with `number` or `boolean`, binary literals, and underscores in integer literals.

| Example | Protected Lua | Recovered Luau | Selected variant (zero-based) |
|---|---|---|---|
| Greeting | [Input](samples/nexus_v4_3.lua) | [Output](outputs/nexus_v4_3.luau) | 5 |
| Background task loop | [Input](samples/nexus_v4_3_task_loop.lua) | [Output](outputs/nexus_v4_3_task_loop.luau) | 3 |

Run these commands from the repository root to inspect the task loop and reproduce its output. The decompiler selects the payload automatically. The `--strict` flag makes the command fail if it cannot recover structured code.

```sh
python -m nexus_deobfuscator inspect samples/nexus_v4_3_task_loop.lua
python -m nexus_deobfuscator decompile samples/nexus_v4_3_task_loop.lua --strict -o task_loop.luau
```

The recovered script ends with a background task that waits one second between prints. The final print runs outside the loop.

```lua
task.spawn(function()
    while true do
        print("test")
        task.wait(1)
    end
end)

print("this still runs")
```

### Remote-key builds

Newer v4.3 wrappers change the transport and add a gate before decoding:

- The payload is a raw `buffer` built from a `u32` table (with trailing `writeu8` bytes), read with `buffer.tostring`; there is no base-85 stage.
- A 34-byte string is mixed into the integrity value after the 12 environment probes and before the stream seed is derived.
- The loader requests a 32-character hex key from a per-script URL such as `https://obfuscating.lol/k?b=<id>` and subtracts a rolling mask from the payload before the two pre-permutation transforms. The mask step is randomized per build (`31` and `237` in the samples). Without the key the Adler-32 check fails and the loader returns an empty result.

Because decoding is static by default, the key must be supplied with `--key HEX` or fetched explicitly with `--fetch-key`. Fetching performs the same plain HTTPS GET the wrapper performs at load time; nothing from the script is executed. The key server turns away anything that does not identify as Roblox, so the fetch sends `Roblox/WinInet`, the User-Agent used by `game:HttpGet` and `HttpService:GetAsync`. The wrapper's `inspect` report includes `remote_key_required`, `remote_key_url` and `remote_key_step`.

| Example | Protected Lua | Recovered Luau | Key | Step |
|---|---|---|---|---|
| Anti-tamper check | [Input](samples/nexus_remote_key.lua) | [Output](outputs/nexus_remote_key.luau) | `95786e11d5cb20eea98c97be570fc4eb` | 31 |
| Anti-tamper check, other URL | [Input](samples/nexus_remote_key_alt.lua) | [Output](outputs/nexus_remote_key_alt.luau) | `5ba43ee29b3f600eeddb37cffed4a8b4` | 237 |

Both samples protect the same script; the second uses a different key endpoint and step, and both recover to identical Luau.

```sh
python -m nexus_deobfuscator decompile samples/nexus_remote_key.lua \
    --key 95786e11d5cb20eea98c97be570fc4eb --strict -o remote_key.luau
python -m nexus_deobfuscator decompile samples/nexus_remote_key_alt.lua --fetch-key --strict -o alt.luau
```

The recovered script is an environment check: it validates Roblox service methods, primitive constructors and global function identity, and spins in a loop when a check fails.

---

## How It Works

The deobfuscator runs a 7-stage static pipeline, with no interpreter and no guessing:

```
┌──────────────────────────────────┐
│  NexusServices Protected Script  │
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  1. Wrapper Extraction           │ ➔ Parses the wrapper, pulls out the
│                                  │   alphabet, seeds, keys and handlers
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  2. Fingerprint Resolution       │ ➔ Picks the genuine payload copy;
│                                  │   the remaining copies are decoys
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  3. Payload Decoding             │ ➔ base-85, Zstandard, byte transforms,
│                                  │   permutation, checksum validation
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  4. Bytecode Recovery            │ ➔ Parses prototypes, classifies the
│                                  │   randomised handlers, decodes opcodes
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  5. Control-Flow Structuring     │ ➔ Folds opaque predicates, builds
│                                  │   dominators and loops, if/while/for
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  6. Expression Recovery          │ ➔ Symbolic stack execution, junk
│                                  │   removal, locals, calls, closures
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│  7. Naming & Cleanup             │ ➔ Readable names, no goto/continue,
│                                  │   declaration merging, formatting
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│   Clean Lua / Luau Source        │
└──────────────────────────────────┘
```

1. **Wrapper Extraction** (`wrapper.py`): Parses the protected file into a Lua AST and pulls out everything the loader needs: the custom base-85 alphabet, per-copy seeds, lengths and checksums, permutation keys, the byte-transform chain, the string cipher key, and the VM dispatch table with all of its handlers. Nothing depends on the randomised variable names.

2. **Fingerprint Resolution** (`variant.py`): A wrapper can ship multiple payload copies that pass every checksum. Only one is genuine. The others are decoys with string constants sabotaged one character at a time (`"Hvmanoid"`, `"RunSerwice"`, `" Instance"`). At load time the wrapper hashes 12 environment probes into an index. This stage evaluates that hash statically, so the decoder always picks the copy a real client would run.

3. **Payload Decoding** (`decoder.py`, `container.py`, `remote_key.py`): Runs base-85 or raw-buffer transport, optional Zstandard decompression, the opt-in remote-key mask, the arithmetic byte transforms, and the inverse permutation. It then parses the checked binary container: five checksummed sections per prototype, constants, nested prototypes, and per-instruction guards. It also handles the producer-compatibility numeric mode some builds need (signed 32-bit products with a truncating remainder).

4. **Bytecode Recovery** (`handlers.py`, `disassembler.py`, `stack.py`) identifies each handler's operation, stack effect, operand mode, branch polarity, and call flags. For table-based operators it checks that a helper returns a single supported expression with its operands in parameter order. It then decodes the per-PC opcode formula and checks stack heights along control-flow edges.

5. **Control-Flow Structuring** (`flow.py`, `decompiler.py`): Folds the obfuscator's opaque predicates (`PUSH_TRUE; CJUMP`, constant arithmetic), builds basic blocks, dominators and natural loops, and uses post-dominators to place joins. The result is `if`/`elseif`/`else`, `while`, `repeat`, numeric and generic `for`, `break`, and short-circuit `and`/`or` with merged compound conditions.

6. **Expression Recovery** (`decompiler.py`): Symbolically executes the stack VM to rebuild expressions and strips junk sequences (`PUSH_NIL; NOT; POP`, `NOT NOT`, triple `SWAP`). It recognises compiler idioms: multiple assignment, `obj:Method()` calls, and table constructors. VM scope cells are mapped to real lexically scoped `local`s, and closures become `local function` / `function a.b()`.

7. **Naming & Cleanup** (`decompiler.py`, `tree.py`): Gives variables readable names from context: `GetService("Players")` gives `Players`, `Instance.new("Frame")` gives `frame`, `ipairs` loops give `index, item`, and cached builtins give `local type = type`. It also removes every `continue` by restructuring, merges declarations, checks that every variable resolves lexically, and pretty-prints with correct precedence.

---

## Verification

The `verify` command runs two independent outputs in Lua 5.4, both against a recording proxy environment:

- the **literal translation**, a near-mechanical rendering of every VM instruction, and
- the **structured decompilation**.

The verifier compares recorded interactions with mock game objects and the values returned by each program. It runs with two random seeds and with the developer flag on and off. Tables are summarized by key count and functions by type. A match only covers the paths exercised by the mock. If the literal translation runs out of instructions after logging events, `prefix-match` means the observed prefix matched (exit 0). An empty prefix fails verification. The test suite checks both v4.3 samples statically.

**Use `verify` only with trusted inputs.** Generated Lua runs in the current process. The instruction hook limits the main Lua thread in steps of 1,000 instructions. It cannot enforce a memory or wall-clock limit.

---

## Quick Start

**Requirements:** Python 3.11 or newer.

```bash
pip install -e .            # luaparser + zstandard
pip install -e ".[verify]"  # adds lupa for the verify command

# Deobfuscate to Roblox Luau
nexus-deobfuscator decompile obfuscated.lua -o clean.luau

# Newer builds gate the payload on a remote key
nexus-deobfuscator decompile obfuscated.lua --key 95786e11d5cb20eea98c97be570fc4eb -o clean.luau
nexus-deobfuscator decompile obfuscated.lua --fetch-key -o clean.luau

# Plain Lua 5.2+ instead
nexus-deobfuscator decompile obfuscated.lua --dialect lua -o clean.lua

# Check the output behaves like the literal translation
nexus-deobfuscator verify obfuscated.lua --key 95786e11d5cb20eea98c97be570fc4eb

# Wrapper metadata, including which payload copy is genuine
nexus-deobfuscator inspect obfuscated.lua

# Bytecode listing with recovered handler names
nexus-deobfuscator disassemble obfuscated.lua -o listing.txt
```

`python -m nexus_deobfuscator …` works the same way.

`--fetch-key` retrieves the key directly over HTTPS, with no Roblox Studio or game client involved. The key server only answers requests that identify as Roblox, so the fetch sends the same User-Agent as `game:HttpGet` and `HttpService:GetAsync` (`Roblox/WinInet`).

A server can send altered data that still passes every checksum. Compare the shared protection code at the top of the output with a file in `outputs/` if strings or numbers look slightly off.

---

## CLI Reference

| Command | Effect |
|---|---|
| `decompile` | Readable structured source (default: Luau) |
| `verify` | Differential check of the readable output; exit code 1 on mismatch |
| `inspect` | Wrapper metadata as JSON, without decoding |
| `decode` | Write the raw decoded container bytes (`-o` required) |
| `disassemble` | Bytecode listing with handler names (`--json`, `--include-handlers`) |
| `ir` | Instruction-level control-flow graph as JSON |

| Flag | Effect |
|---|---|
| `-o`, `--output <path>` | Write output here (never overwrites an existing file) |
| `--dialect luau\|lua` | Roblox Luau (default) or Lua 5.2+ |
| `--strict` | Fail instead of falling back when structuring is impossible |
| `--low-level` | Literal per-instruction translation (`goto`-based, explicit VM scopes) |
| `--fallback` | Annotated low-level instruction listing |
| `--variant INDEX` | Force a zero-based payload copy (default: the genuine one from the fingerprint) |
| `--salvage` | Continue past section checksum mismatches |
| `--key <hex>` | Remote key for wrappers that require one (the full response, `32+` hex characters) |
| `--fetch-key` | Fetch the remote key from the URL embedded in the wrapper (one HTTPS GET) |
| `--budget <n>` | Lua instruction budget per `verify` run (minimum 1,000, rounded down to a multiple of 1,000) |

---

## Library

```python
from pathlib import Path
from nexus_deobfuscator.wrapper import extract
from nexus_deobfuscator.decoder import decode
from nexus_deobfuscator.container import parse_container
from nexus_deobfuscator.decompiler import render_structured

wrapper = extract(Path("obfuscated.lua").read_text(encoding="utf-8"))
decoded = decode(wrapper, wrapper.genuine_variant, key="95786e11d5cb20eea98c97be570fc4eb")
root = parse_container(decoded.data, wrapper)

print(render_structured(root, wrapper, dialect="luau"))
```

`key` is optional and only needed when `wrapper.key_step` is non-zero. It accepts a hex string or 16 raw bytes; `nexus_deobfuscator.remote_key.fetch_key(wrapper.key_url)` retrieves it from the wrapper's URL.

---

## Testing

```bash
pip install -e ".[test]"
pytest
```

GitHub Actions runs the suite on pushes to `main` and on pull requests. For each v4.3 sample, the tests validate all payload copies, check the selected variant, and compare the recovered source with the checked-in Luau file. Remote-key samples are decoded with fixed keys so the suite makes no network requests. The suite also covers all three copies of each earlier sample, malformed varints, stack analysis, synthetic VM programs, CLI round trips, and differential runs of the three original samples in Lua. A full run takes a few minutes.

### Large v4.3 files

The parser keeps large, unescaped payload strings outside the Lua lexer. The decoder validates the selected payload once and reuses the parsed container. Handler analysis runs once per selector for each binding pass.

Run `python -m pytest -q tests/test_large.py` to check a generated 12 MB wrapper, 10,000 extra statements, arithmetic near signed integer boundaries, and fallback behavior. The tests derive these inputs from the v4.3 greeting sample and do not execute the generated code.

---

## Project Layout

```
nexus_deobfuscator/
  cli.py            Command-line interface

  wrapper.py        1. Wrapper extraction (alphabet, seeds, keys, handlers)
  variant.py        2. Genuine payload copy selection (environment fingerprint)
  decoder.py        3. Payload decoding (base-85/buffer, Zstandard, transforms, remote key)
  remote_key.py     3. Remote-key masking and opt-in HTTPS key fetch
  container.py      3. Checked container and prototype parser
  handlers.py       4. Handler classification, call-mode detection
  stack.py          4. Stack-height dataflow
  flow.py           5. Blocks, dominators, loops, opaque-predicate folding
  decompiler.py     5-7. Structuring, expression recovery, naming, cleanup
  tree.py           Lua AST and pretty printer

  verifier.py       The verify command (real-Lua differential runs)
  translator.py     Literal translation used as the verification reference
  valueflow.py      Value-flow lowering for the literal translation
  lifter.py         Straight-line lifting for the literal translation

  disassembler.py   Text / JSON disassembly, low-level listing
  ir.py             Control-flow graph JSON export
  model.py          Instruction / Prototype data types
  syntax.py         Lua parser helpers and constant evaluator
  errors.py         Shared error type

samples/            Protected scripts used by the tests
outputs/            Deobfuscated output for each sample
tests/              pytest suite
.github/workflows/  CI (runs the full test suite)
```

---

## Limitations

- **Size limits apply to individual payloads.** The wrapper can exceed 16 MiB because it stores multiple copies. Each decoded transport payload and its decompressed data are limited to 16 MiB. The container reader also limits the program to 3 million instructions, 100,000 prototypes and 100 levels of child nesting. Available memory and expression depth can impose lower limits.

- **Some builds require a remote key.** Newer v4.3 wrappers embed a key URL and fail their payload checksum without the key. Supply it with `--key` or opt in to a network fetch with `--fetch-key`; static decoding otherwise never touches the network.
- **Names, comments and formatting are gone.** The obfuscator erases them, so variables get generated names (`v12`, `arg2`) unless context gives a better one, such as `GetService("Players")` → `Players`.
- **Irreducible control flow is not structured.** If a function can't be expressed with `if`/`while`/`for`, `decompile` falls back to the literal translation for that output and prints a note on stderr. Pass `--strict` to make that an error instead.
- **Built against the NexusServices wrapper family in [`samples/`](samples).** Other versions of the obfuscator may change the wrapper layout. Unknown handlers or structures are reported as errors, never silently skipped or guessed.

---

## License

MIT. See [LICENSE](LICENSE).
