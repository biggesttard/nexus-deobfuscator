"""NexusServices Deobfuscator.

Static deobfuscation and decompilation of Lua/Luau scripts protected by the
NexusServices stack-VM obfuscator. Pipeline, in order:

  wrapper -> variant -> decoder -> container
  -> handlers -> stack -> flow -> decompiler

The protected script is never executed. See README.md for usage.
"""

__version__ = "0.1.0"
