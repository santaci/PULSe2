"""
Combined VCF to MLG / haplotype image pipeline.

Reads a VCF directly via vcfpp, applies MAC filter, and generates images via
a sliding window — all without writing intermediate CSV files. Output is a
single compressed .npz file.

Image type (-imageType):
  mlg  (default)  haplotypes are summed in pairs into diploid MLGs (0/1/2);
                  one image row per diploid individual   -> (n_hap/2, cols)
  hap             haplotypes are used as they are (0/1, needs a phased VCF);
                  one image row per haplotype            -> (n_hap, cols)

Memory strategy:
  - haps array stays in main process as int8 (1 byte/element)
  - workers receive only a window index and read from the shared array
    via copy-on-write fork semantics (Unix)
  - images are written directly into a pre-allocated memmap on disk
  - final memmap is saved as compressed .npz and deleted

Usage:
    python vcf_to_images.py \\
        -fileNameVCF VCF_datasets/chr2_filtered.vcf.gz \\
        -out         Image_datasets/chr2_mlg \\
        -imageType   mlg \\
        -nHap        1548 \\
        -chromName   chr2 \\
        -nProc       20

    # Haplotype images instead of MLGs
    python vcf_to_images.py ... -out Image_datasets/chr2_hap -imageType hap

    # Non-default outer stride (default 500 = non-overlapping)
    python vcf_to_images.py ... -stride 250
"""

import numpy as np
import argparse
import os
import sys
import tempfile
from multiprocessing import Pool, cpu_count

import vcf_fast_reader

parser = argparse.ArgumentParser(
    description='VCF to MLG or haplotype images (no intermediate CSV files)')
parser.add_argument('-fileNameVCF', type=str, required=True,
                    help='VCF file (.vcf.gz, bgzipped + tabix indexed)')
parser.add_argument('-out',         type=str, required=True,
                    help='Output prefix (saves {out}.npz and {out}_pos.txt)')
parser.add_argument('-nHap',        type=int, required=True,
                    help='Number of haplotypes in VCF')
parser.add_argument('-imageType',   type=str, choices=['mlg', 'hap'], default='mlg',
                    help="'mlg' = diploid MLG images (default), "
                         "'hap' = haplotype images (phased VCF)")
parser.add_argument('-chromName',   type=str, default=None,
                    help='Chromosome name for region query (e.g. chr2)')
parser.add_argument('-stride',      type=int, default=500,
                    help='Outer window stride in SNPs (default: 500 = non-overlapping)')
parser.add_argument('-winSNPs',     type=int, default=500,
                    help='Outer window size in SNPs (default: 500)')
parser.add_argument('-nProc',       type=int, default=0,
                    help='Number of parallel workers (default: all CPUs)')
parser.add_argument('--noSingletonFilter', action='store_true',
                    help='Do not remove singleton sites (default: filter singletons)')

args   = parser.parse_args()
nProc  = args.nProc if args.nProc > 0 else cpu_count()
IMAGE_TYPE = args.imageType

# Inner sliding window parameters (match existing image gen scripts)
INNER_WIN    = 25
INNER_STRIDE = 2
DATA_RANGE   = args.winSNPs

# Pre-compute output image dimensions
N_COLS = 0
d = 0
while d * INNER_STRIDE + INNER_WIN < DATA_RANGE:
    N_COLS += 1
    d += 1

# ---------------------------------------------------------------------------
# Step 1 — Read VCF with vcfpp
# ---------------------------------------------------------------------------
vcf_path = args.fileNameVCF
print(f"Reading {vcf_path} with vcfpp ...")

region = args.chromName if args.chromName else ""
raw_chrom, raw_pos, haps = vcf_fast_reader.read_vcf_biallelic(
    vcf_path, region=region, samples="", drop_missing=True
)

pos  = np.array(raw_pos,   dtype=np.int64)
haps = np.asarray(haps,    dtype=np.int8)   # (n_haps, n_sites)

n_hap, n_sites = haps.shape
n_diploid      = n_hap // 2
n_rows         = n_diploid if IMAGE_TYPE == 'mlg' else n_hap   # image rows
print(f"  {n_sites:,} sites  |  {n_hap} haplotypes ({n_diploid} diploid)")
print(f"  Image type: {IMAGE_TYPE}")
if n_hap != args.nHap:
    print(f"  WARNING: VCF has {n_hap} haplotypes but -nHap is {args.nHap}")
if IMAGE_TYPE == 'mlg' and n_hap % 2:
    sys.exit("ERROR: odd number of haplotypes; cannot pair them into MLGs.")

# ---------------------------------------------------------------------------
# Step 2 — MAC filter (remove singletons)
# ---------------------------------------------------------------------------
if args.noSingletonFilter:
    print("  Singleton filtering disabled")
else:
    col_sums  = haps.sum(axis=0).astype(np.int32)
    mac_mask  = (col_sums > 1) & (col_sums < n_hap - 1)
    haps      = haps[:, mac_mask]
    pos       = pos[mac_mask]
    n_sites   = haps.shape[1]
    print(f"  {n_sites:,} sites after singleton removal")

# ---------------------------------------------------------------------------
# Step 3 — Compute window indices
# ---------------------------------------------------------------------------
window_starts = list(range(0, n_sites - DATA_RANGE + 1, args.stride))
n_windows     = len(window_starts)
print(f"  {n_windows:,} windows  (stride={args.stride} SNPs, "
      f"window={DATA_RANGE} SNPs)")
print(f"  Image shape per window: ({n_rows}, {N_COLS})")

if n_windows == 0:
    print("No windows — exiting.")
    sys.exit(0)

# ---------------------------------------------------------------------------
# Step 4 — Pre-allocate memory-mapped output array on disk
# ---------------------------------------------------------------------------
os.makedirs(os.path.dirname(os.path.abspath(args.out)) or '.', exist_ok=True)
tmp_dir     = os.path.dirname(os.path.abspath(args.out)) or '.'
mmap_path   = os.path.join(tmp_dir, '_tmp_images.dat')
pos_out     = np.full(n_windows, np.nan, dtype=np.float64)

images_mmap = np.memmap(mmap_path, dtype=np.float64, mode='w+',
                         shape=(n_windows, n_rows, N_COLS))

print(f"\nPre-allocated memmap: {images_mmap.nbytes / 1e9:.2f} GB  "
      f"→  {mmap_path}")

# ---------------------------------------------------------------------------
# Step 5 — Worker function
#   Each worker receives a window start index and reads from the global
#   haps / pos arrays via copy-on-write fork semantics.
#   Returns (window_idx, image_float32, SNP_mid) or (window_idx, None, None)
# ---------------------------------------------------------------------------

# Make haps and pos available to workers via global (fork-safe)
_HAPS = None
_POS  = None

def _init_worker(haps_arr, pos_arr):
    global _HAPS, _POS
    _HAPS = haps_arr
    _POS  = pos_arr


def _process_window(args_tuple):
    win_idx, start = args_tuple
    global _HAPS, _POS

    hap_win = _HAPS[:, start:start + DATA_RANGE]   # (n_haps, DATA_RANGE)
    pos_win = _POS[start:start + DATA_RANGE]

    if IMAGE_TYPE == 'mlg':
        # Convert haplotypes → diploid MLGs (0/1/2)
        mlg = hap_win[0::2].astype(np.int16) + hap_win[1::2].astype(np.int16)
    else:
        # Keep haplotypes as they are (0/1)
        mlg = hap_win.astype(np.int16)
    # mlg: (n_rows, DATA_RANGE)

    all_cols = []
    all_mids = []

    d = 0
    while d * INNER_STRIDE + INNER_WIN < DATA_RANGE:
        slc = mlg[:, d * INNER_STRIDE: d * INNER_STRIDE + INNER_WIN]
        # slc: (n_rows, INNER_WIN)

        reref = np.empty_like(slc, dtype=np.float64)
        for c in range(INNER_WIN):
            col   = slc[:, c].astype(np.float64)
            s     = col.sum()
            if s > slc.shape[0] / 2:
                if IMAGE_TYPE == 'mlg':
                    # Same operation, in the same order, as nonc_image_gen_ms.py
                    # so simulated (.ms) and empirical (VCF) MLG images are
                    # polarised identically.  NOTE: on 0/1/2 MLG data this maps
                    # 0->1, 1->0, 2->0 (it is a clean 0<->1 swap only for
                    # haplotypes).  Do not "fix" it here without changing
                    # nonc_image_gen_ms.py and regenerating the training images.
                    flipped       = col.copy()
                    flipped[flipped == 1] = 2
                    flipped[flipped == 0] = 1
                    flipped[flipped == 2] = 0
                    reref[:, c]   = flipped
                else:
                    # flip so the minor allele is 1 (haplotype 0/1 encoding)
                    reref[:, c]   = 1.0 - col
            else:
                reref[:, c]   = col

        # L1 norm per row (individual / haplotype) across the inner window, then sort
        norms  = np.linalg.norm(reref, axis=1, ord=1)
        norms.sort()
        all_cols.append(norms)


        mid_col   = d * INNER_STRIDE + 12
        all_mids.append(float(pos_win[mid_col]) if mid_col < DATA_RANGE else float(pos_win[-1]))
        d += 1

    if not all_cols:
        return win_idx, None, None

    img = np.array(all_cols, dtype=np.float64).T   # (n_rows, N_COLS)

    mid_len = len(all_mids) // 2
    SNP_mid = (all_mids[mid_len - 1] + all_mids[mid_len]) / 2

    return win_idx, img, SNP_mid


# ---------------------------------------------------------------------------
# Step 6 — Parallel processing, streaming results into memmap
# ---------------------------------------------------------------------------
tasks     = list(enumerate(window_starts))
n_valid   = 0
n_fail    = 0

print(f"\nProcessing {n_windows:,} windows using {nProc} worker(s) ...")

with Pool(processes=nProc,
          initializer=_init_worker,
          initargs=(haps, pos)) as pool:

    for win_idx, img, mid in pool.imap(_process_window, tasks, chunksize=16):
        if img is None:
            n_fail += 1
            continue
        images_mmap[win_idx] = img
        pos_out[win_idx]     = mid
        n_valid += 1
        if n_valid % 1000 == 0:
            images_mmap.flush()
            print(f"  {n_valid:,} / {n_windows:,} windows processed ...",
                  end='\r')

images_mmap.flush()
print(f"\n  Done: {n_valid:,} valid  |  {n_fail:,} failed")

# ---------------------------------------------------------------------------
# Step 7 — Save compressed output and clean up memmap
# ---------------------------------------------------------------------------
# Trim to valid windows only (some may have been skipped at chromosome ends)
valid_mask = ~np.isnan(pos_out)
images_out = np.array(images_mmap[valid_mask], dtype=np.float64)
pos_valid  = pos_out[valid_mask]

del images_mmap
os.remove(mmap_path)

out_npz = f'{args.out}.npz'
np.savez_compressed(out_npz, images=images_out)
np.savetxt(f'{args.out}_pos.txt', pos_valid)

print(f"\nSaved:")
print(f"  Images  : {out_npz}  {images_out.shape}  "
      f"({os.path.getsize(out_npz)/1e6:.1f} MB compressed)")
print(f"  Positions: {args.out}_pos.txt")
print(f"\nNumber of images: {images_out.shape[0]:,}")
print("Done.")
