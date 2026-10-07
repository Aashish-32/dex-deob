# R8 rules for obfuscating a REAL app's compiled classes for evaluation.
#
# We never run the result, we only decompile it, so we can ignore the app's own
# keep rules (Hilt, Compose, reflection) that would otherwise keep most of the
# meaningful class names. Everything in the app's code gets renamed, and
# mapping.txt holds ground truth for all of it.
#
# The app's libraries (Kotlin stdlib, Compose, Hilt, ...) are not passed to R8, so
# references to them are missing classes: -ignorewarnings lets R8 proceed anyway.

-dontshrink
-dontoptimize
-ignorewarnings
-dontwarn **

# Lowercase-only class names: on a case-insensitive filesystem (Windows, macOS)
# classes `A` and `a` would decompile to the same file and overwrite each other.
-dontusemixedcaseclassnames
