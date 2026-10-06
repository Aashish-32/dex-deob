# R8 configuration for building the ground-truth dataset.
#
# We keep only the entry point and let R8 rename everything it transitively
# reaches. Shrinking and optimization are disabled so that every class and
# member survives into the DEX and appears in mapping.txt — we want a complete
# ground truth, not a minimized app.

-keep public class com.example.app.Main {
    public static void main(java.lang.String[]);
}

-dontshrink
-dontoptimize
-dontwarn **

# Keep the mapping readable and stable.
-useuniqueclassmembernames
-printmapping mapping.txt
