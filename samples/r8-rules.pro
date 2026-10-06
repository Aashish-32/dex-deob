# R8 configuration for building the ground-truth dataset.
#
# We keep only the entry point and let R8 rename everything it transitively
# reaches. Shrinking and optimization are disabled so that every class and
# member survives into the DEX and appears in mapping.txt — we want a complete
# ground truth, not a minimized app.

# Keep every app's entry point; R8 renames everything it transitively reaches.
-keep class * {
    public static void main(java.lang.String[]);
}

-dontshrink
-dontoptimize
-dontwarn **

# NOTE: the mapping file is written via R8's --pg-map-output flag (see
# tools/build_dataset.py). Do not add -printmapping here: R8 resolves its
# relative path against this rules file's directory and would clobber the
# hand-written samples/mapping.txt.
