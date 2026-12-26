"""Command-line interface: ``nexus-deobfuscator`` / ``python -m nexus_deobfuscator``.

Commands:
  decompile    readable structured Luau or Lua (the main entry point)
  verify       differential check of the readable output
  inspect      wrapper metadata as JSON, including the genuine payload copy
  decode       raw decoded container bytes
  disassemble  bytecode listing with recovered handler names
  ir           control-flow graph as JSON

Every command decodes the genuine payload copy unless ``--variant`` is given.
Outputs are never overwritten. Errors exit with code 2.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import __version__
from .container import parse_container
from .decoder import decode_with_root
from .disassembler import disassemble, disassemble_json, low_level_fallback
from .errors import RecoveryError
from .remote_key import fetch_key
from .wrapper import extract
from .ir import program_ir
from .handlers import bind_handlers
from .translator import render_lua
from .decompiler import render_structured


def _source(path):
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        raise RecoveryError(f'Cannot read {path}: {exc}') from exc


def _output(path, content, *, binary=False):
    if path is None:
        if binary:
            raise RecoveryError('Binary output requires -o/--output')
        stream = getattr(sys.stdout, 'buffer', None)
        try:
            if stream is None:
                sys.stdout.write(content)
                sys.stdout.flush()
            else:
                # Always UTF-8: decompiled strings may not fit the console code page.
                stream.write(content.encode('utf-8'))
                stream.flush()
        except BrokenPipeError:
            # Output piped into e.g. `head`; stop quietly like other CLI tools.
            import os
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return
    try:
        with path.open('xb') as stream:
            stream.write(content if binary else content.encode('utf-8'))
    except FileExistsError as exc:
        raise RecoveryError(f'Output already exists: {path}') from exc
    except OSError as exc:
        raise RecoveryError(f'Cannot write {path}: {exc}') from exc


def _variant(wrapper, requested):
    """Default to the payload copy the wrapper itself would load."""
    if requested is not None:
        return requested
    if wrapper.genuine_variant is None:
        print('nexus-deobfuscator: environment fingerprint not recognised; decoding variant 0, '
              'whose strings may be decoys', file=sys.stderr)
        return 0
    return wrapper.genuine_variant


def _resolve_key(wrapper, args):
    """Resolve the optional remote key from --key or --fetch-key."""
    requested = getattr(args, 'key', None)
    fetch = getattr(args, 'fetch_key', False)
    if fetch:
        if not wrapper.key_url:
            raise RecoveryError('Wrapper does not use a remote key')
        fetched = fetch_key(wrapper.key_url)
        print(f'nexus-deobfuscator: fetched remote key {fetched} from {wrapper.key_url}',
              file=sys.stderr)
        return fetched
    return requested


def _key_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--key', metavar='HEX',
                       help='remote key for wrappers that require one (the full response, 32+ hex characters)')
    group.add_argument('--fetch-key', action='store_true',
                       help='fetch the remote key from the URL embedded in the wrapper')


def _recover(path, variant, *, salvage=False, key=None):
    wrapper = extract(_source(path))
    decoded, root = decode_with_root(wrapper, _variant(wrapper, variant), key=key)
    if root is None:
        root = parse_container(decoded.data, wrapper, strict_checksums=not salvage)
    return wrapper, decoded, root


def _verify(args, root, wrapper, key):
    from .verifier import differential_check
    reference = render_lua(root, wrapper)
    # Structuring mutates nothing in the prototypes, but recover again to stay independent.
    _, _, fresh = _recover(args.input, args.variant, salvage=args.salvage, key=key)
    candidate = render_structured(fresh, wrapper, dialect='lua')
    lines, failed = [], False
    reports = differential_check(reference, candidate, budget=args.budget, packed_reference=True)
    for (seed, dev_flag), report in reports:
        status = 'ok' if report.ok else 'MISMATCH'
        if report.ok and report.reference_exhausted:
            status = 'prefix-match (reference budget exhausted)'
        failed |= not report.ok
        lines.append(f'seed={seed} dev_flag={str(dev_flag).lower()} {status} '
                     f'events={report.compared_events}'
                     + (f' {report.mismatch}' if report.mismatch else ''))
    _output(args.output, '\n'.join(lines) + '\n')
    return 1 if failed else 0


def _parser():
    parser = argparse.ArgumentParser(prog='nexus-deobfuscator', description='Statically recover NexusServices Lua VM payloads.')
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    sub = parser.add_subparsers(dest='command', required=True)

    inspect = sub.add_parser('inspect', help='extract wrapper metadata without decoding a payload')
    inspect.add_argument('input', type=Path)
    inspect.add_argument('-o', '--output', type=Path)

    decode_parser = sub.add_parser('decode', help='decode one variant and save container bytes')
    decode_parser.add_argument('input', type=Path)
    decode_parser.add_argument('--variant', type=int, default=None,
                               help='payload copy to decode (default: the genuine one)')
    decode_parser.add_argument('-o', '--output', type=Path, required=True)
    decode_parser.add_argument('--strict-container', action='store_true',
                               help='do not write output if a section checksum fails')
    _key_options(decode_parser)

    for command, help_text in [('disassemble', 'print checked bytecode with wrapper-derived handler names'),
                               ('decompile', 'emit readable structured Lua (if/while/for, named locals)'),
                               ('verify', 'differentially test structured output against the literal translation'),
                               ('ir', 'build an instruction-level CFG JSON report')]:
        item = sub.add_parser(command, help=help_text)
        item.add_argument('input', type=Path)
        item.add_argument('--variant', type=int, default=None,
                          help='payload copy to decode (default: the genuine one; others are decoys)')
        item.add_argument('-o', '--output', type=Path)
        item.add_argument('--salvage', action='store_true',
                          help='continue past section checksum mismatches; guards remain strict')
        _key_options(item)
        if command == 'disassemble':
            item.add_argument('--json', action='store_true')
            item.add_argument('--include-handlers', action='store_true')
        elif command == 'decompile':
            mode = item.add_mutually_exclusive_group()
            mode.add_argument('--fallback', action='store_true',
                              help='write the low-level listing instead of generated Lua source')
            mode.add_argument('--low-level', action='store_true',
                              help='write the literal per-instruction translation (goto-based, VM scopes)')
            item.add_argument('--dialect', choices=('luau', 'lua'), default='luau',
                              help='luau (Roblox, default) or lua (5.2+: continue becomes goto)')
            item.add_argument('--strict', action='store_true',
                              help='fail instead of falling back to the literal translation')
        elif command == 'verify':
            item.add_argument('--budget', type=int, default=2_000_000,
                              help='Lua instruction budget per run')
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.command == 'inspect':
            wrapper = extract(_source(args.input))
            document = {
                'format': 'nexus-wrapper-inspection-v1', 'version': __version__,
                'source_sha256': wrapper.source_hash,
                'signature': wrapper.signature.decode('ascii', errors='replace'),
                'payload_variants': len(wrapper.payloads),
                'genuine_variant': wrapper.genuine_variant,
                'payload_character_lengths': [len(item) for item in wrapper.payloads],
                'alphabet_size': len(wrapper.alphabet), 'seeds': wrapper.seeds,
                'stream_adler32': wrapper.checksums, 'decoded_lengths': wrapper.lengths,
                'permutation_multipliers': wrapper.permutation_multipliers,
                'permutation_addends': wrapper.permutation_addends,
                'handler_count': len(wrapper.handlers),
                'dispatch_add': wrapper.dispatch_add, 'dispatch_modulus': wrapper.dispatch_modulus,
                'remote_key_required': bool(wrapper.key_step),
                'remote_key_url': wrapper.key_url or None,
                'remote_key_step': wrapper.key_step or None,
                'notes': [
                    'Decoded payload variants are validated against container section checksums and instruction guards.',
                    'Handler labels are structural classifications, not a complete VM semantic specification.',
                ],
            }
            _output(args.output, json.dumps(document, indent=2) + '\n')
            return 0

        if args.command == 'decode':
            wrapper = extract(_source(args.input))
            args.variant = _variant(wrapper, args.variant)
            key = _resolve_key(wrapper, args)
            decoded, root = decode_with_root(wrapper, args.variant, key=key)
            validation_error = None
            try:
                if root is None:
                    root = parse_container(decoded.data, wrapper)
            except RecoveryError as exc:
                validation_error = exc
                if args.strict_container:
                    raise
            _output(args.output, decoded.data, binary=True)
            validation = (f'container=valid prototypes={len(list(root.walk()))}' if root is not None
                          else f'container=invalid reason={validation_error}')
            print(f'variant={args.variant} bytes={len(decoded.data)} {validation} '
                  f'numeric_mode={decoded.numeric_mode} '
                  f'sha256={hashlib.sha256(decoded.data).hexdigest()}', file=sys.stderr)
            for diagnostic in decoded.diagnostics:
                print(f'diagnostic: {diagnostic}', file=sys.stderr)
            return 0

        key_flags = getattr(args, 'key', None) is not None or getattr(args, 'fetch_key', False)
        key = _resolve_key(extract(_source(args.input)), args) if key_flags else None
        wrapper, decoded, root = _recover(args.input, args.variant, salvage=args.salvage, key=key)
        if args.command == 'disassemble':
            content = disassemble_json(root, wrapper) if args.json else disassemble(
                root, wrapper, include_handlers=args.include_handlers)
        elif args.command == 'decompile':
            if args.fallback:
                content = low_level_fallback(root, wrapper)
            elif args.low_level:
                content = render_lua(root, wrapper)
            else:
                try:
                    content = render_structured(root, wrapper, dialect=args.dialect)
                except (RecoveryError, RecursionError) as exc:
                    if args.strict:
                        raise
                    print(f'nexus-deobfuscator: structured recovery failed ({exc}); '
                          'writing the literal translation instead', file=sys.stderr)
                    content = render_lua(root, wrapper)
        elif args.command == 'verify':
            return _verify(args, root, wrapper, key)
        else:
            bind_handlers(root, wrapper)
            content = json.dumps(program_ir(root), indent=2, ensure_ascii=False) + '\n'
        _output(args.output, content)
        return 0
    except RecursionError:
        print('nexus-deobfuscator: input nesting exceeds the supported depth', file=sys.stderr)
        return 2
    except RecoveryError as exc:
        print(f'nexus-deobfuscator: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
