"""
arcpy-batch-clip-agol | merge_chunks.py
=========================================
Merges all batch output feature classes produced by batch_clip.py into a
single final feature class.

Run this after batch_clip.py has finished (or once you are happy with the
progress so far and want to see partial results).

Usage
-----
Run in the ArcGIS Pro Python window:
    exec(open(r"C:\\Path\\To\\merge_chunks.py").read())
"""

import arcpy
import datetime
import sys


# =============================================================================
# CONFIGURATION — must match the settings used in batch_clip.py
# =============================================================================

OUTPUT_GDB = r"C:\Users\YourName\Documents\Data\Processing.gdb"

# Name for the merged final output feature class (inside OUTPUT_GDB)
FINAL_NAME = "TitleInfo_Clipped_Final"

# Prefix used for chunk names in batch_clip.py (default: "clip_")
CHUNK_PREFIX = "clip_"

# =============================================================================


def log(msg: str) -> None:
    line = f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line)
    sys.stdout.flush()
    arcpy.AddMessage(line)


def main() -> None:
    arcpy.env.workspace = OUTPUT_GDB
    final_fc = f"{OUTPUT_GDB}\\{FINAL_NAME}"

    log("=" * 65)
    log("MERGE CHUNKS — combining batch outputs into final layer")
    log(f"  Source GDB   : {OUTPUT_GDB}")
    log(f"  Chunk prefix : {CHUNK_PREFIX}")
    log(f"  Final output : {final_fc}")
    log("=" * 65)

    log("\nScanning for batch chunks...")
    all_chunks = arcpy.ListFeatureClasses(f"{CHUNK_PREFIX}*")

    if not all_chunks:
        log(f"No feature classes found with prefix '{CHUNK_PREFIX}'.")
        log("Check that OUTPUT_GDB and CHUNK_PREFIX match your batch_clip.py settings.")
        sys.exit(1)

    log(f"Found {len(all_chunks):,} chunks. Checking which contain features...")

    non_empty = []
    for i, chunk in enumerate(sorted(all_chunks), 1):
        count = int(arcpy.management.GetCount(chunk)[0])
        if count > 0:
            non_empty.append(chunk)
        if i % 500 == 0:
            log(f"  Checked {i:,} / {len(all_chunks):,} chunks ({len(non_empty):,} non-empty so far)...")

    log(f"\n{len(non_empty):,} chunks contain data out of {len(all_chunks):,} total.")

    if not non_empty:
        log("All chunks are empty — nothing to merge.")
        sys.exit(0)

    if arcpy.Exists(final_fc):
        log(f"Deleting existing output: {FINAL_NAME}")
        arcpy.management.Delete(final_fc)

    log(f"Merging {len(non_empty):,} chunks (this may take a while)...")
    arcpy.management.Merge(non_empty, final_fc)

    final_count = int(arcpy.management.GetCount(final_fc)[0])
    log("\n" + "=" * 65)
    log(f"MERGE COMPLETE")
    log(f"  Chunks merged : {len(non_empty):,}")
    log(f"  Total features: {final_count:,}")
    log(f"  Output        : {final_fc}")
    log("=" * 65)


if __name__ == "__main__":
    main()
