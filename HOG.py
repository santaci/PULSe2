"""
Genome-wide HOG feature extraction from per-chromosome .npz image files.
Processes one chromosome at a time to avoid RAM exhaustion.
Saves per-chromosome HOG temp files then concatenates into one output.

Usage:
    python hog_genome_wide.py -pipeline P2 -nProc 20

    # Custom chromosome list or prefix
    python hog_genome_wide.py -pipeline P2 -nProc 20 \
        -chroms 1 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 \
        -imgPref Image_datasets/chr -imgSuf _mlg \
        -out HOG_datasets/genome_mlg
"""

import numpy as np
import cv2
from skimage.feature import hog
import argparse
import os
from multiprocessing import Pool, cpu_count

parser = argparse.ArgumentParser(description='Genome-wide HOG extraction')
parser.add_argument('-pipeline', type=str, choices=['P1', 'P2'], required=True)
parser.add_argument('-nProc',    type=int, default=0)
parser.add_argument('-chroms',   type=str, nargs='+',
                    default=['1'] + [str(i) for i in range(3, 23)],
                    help='Chromosome names (default: 1 3..22)')
parser.add_argument('-imgPref',  type=str, default='Image_datasets/chr',
                    help='Path prefix before chromosome name')
parser.add_argument('-imgSuf',   type=str, default='_mlg',
                    help='Suffix after chromosome name, before .npz/.npy')
parser.add_argument('-out',      type=str, default=None,
                    help='Output prefix (default: HOG_datasets/<imgSuf>)')
parser.add_argument('-keepTmp',  action='store_true',
                    help='Keep per-chromosome temp HOG files after concatenating')

args  = parser.parse_args()
nProc = args.nProc if args.nProc > 0 else cpu_count()

if args.pipeline == 'P2':
    pp = 0; ort = 6; pix = 16; cel = 3
elif args.pipeline == 'P1':
    pp = 1; ort = 9; pix = 16; cel = 3

suffix = f'{pp}_{ort}{pix}{cel}'
out_prefix = args.out or f'HOG_datasets/genome{args.imgSuf}'
os.makedirs('HOG_datasets', exist_ok=True)

print(f'Pipeline {args.pipeline}: pp={pp} ort={ort} pix={pix} cel={cel}')
print(f'Chromosomes: {args.chroms}')

# ---------------------------------------------------------------------------
# Helper: load a chromosome image array via mmap (handles .npz and .npy)
# ---------------------------------------------------------------------------
def load_chrom(c):
    npz_path = f'{args.imgPref}{c}{args.imgSuf}.npz'
    npy_path = f'{args.imgPref}{c}{args.imgSuf}.npy'
    tmp_path = f'{args.imgPref}{c}{args.imgSuf}_tmp_mmap.npy'

    if os.path.exists(npz_path):
        if not os.path.exists(tmp_path):
            print(f"    Extracting {npz_path} to temp mmap ...")
            with np.load(npz_path) as _z:
                arr = _z[_z.files[0]]                 # decompress ONCE, into RAM
                tmp = np.lib.format.open_memmap(
                    tmp_path, mode='w+', dtype=arr.dtype, shape=arr.shape)
                tmp[:] = arr                          # single bulk copy
                tmp.flush()
                del tmp, arr
        return np.load(tmp_path, mmap_mode='r'), tmp_path
    elif os.path.exists(npy_path):
        return np.load(npy_path, mmap_mode='r'), None
    else:
        return None, None

# ---------------------------------------------------------------------------
# Compute HOG feature length from first available chromosome
# ---------------------------------------------------------------------------
n_feat = None
for c in args.chroms:
    ds, _ = load_chrom(c)
    if ds is not None:
        img = ds[0].astype(np.uint8)
        if pp == 1:
            img = cv2.equalizeHist(img)
        feat, _ = hog(img, orientations=ort, pixels_per_cell=(pix, pix),
                      cells_per_block=(cel, cel), visualize=True,
                      block_norm='L2-Hys')
        n_feat = len(feat)
        print(f'HOG feature vector length: {n_feat:,}')
        del ds
        break

if n_feat is None:
    raise RuntimeError("No chromosome image files found")

# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------
_DATASET = None

def _init(ds):
    global _DATASET
    _DATASET = ds

def _worker(i):
    img = _DATASET[i].astype(np.uint8)
    if pp == 1:
        img = cv2.equalizeHist(img)
    feat, _ = hog(img, orientations=ort, pixels_per_cell=(pix, pix),
                  cells_per_block=(cel, cel), visualize=True,
                  block_norm='L2-Hys')
    return feat

# ---------------------------------------------------------------------------
# Process each chromosome — save temp HOG file per chromosome
# ---------------------------------------------------------------------------
tmp_hog_files = []
total_windows = 0

for c in args.chroms:
    tmp_hog = f'HOG_datasets/chr{c}{args.imgSuf}_hog_tmp.npy'
    tmp_hog_files.append((c, tmp_hog))

    if os.path.exists(tmp_hog):
        n = np.load(tmp_hog, mmap_mode='r').shape[0]
        print(f'  chr{c}: {n:,} windows (cached HOG) ✓')
        total_windows += n
        continue

    ds, mmap_tmp = load_chrom(c)
    if ds is None:
        print(f'  chr{c}: not found — skipping')
        tmp_hog_files[-1] = (c, None)
        continue

    n = ds.shape[0]
    print(f'  chr{c}: {n:,} windows, extracting HOG ...')
    feats = np.empty((n, n_feat), dtype=np.float64)

    with Pool(nProc, initializer=_init, initargs=(ds,)) as pool:
        for i, f in enumerate(pool.imap(_worker, range(n), chunksize=16)):
            feats[i] = f
            if (i + 1) % 5000 == 0:
                print(f'    {i+1:,} / {n:,} ...', end='\r')

    np.save(tmp_hog, feats)
    total_windows += n
    print(f'  chr{c}: {n:,} windows done → {tmp_hog}')
    del feats, ds

# ---------------------------------------------------------------------------
# Concatenate all chromosome HOG files into one
# ---------------------------------------------------------------------------
print(f'\nConcatenating {total_windows:,} windows into final HOG array ...')

valid = [(c, p) for c, p in tmp_hog_files if p and os.path.exists(p)]

# Pre-allocate final array
final_hog = np.empty((total_windows, n_feat), dtype=np.float64)
idx = 0
for c, p in valid:
    arr = np.load(p, mmap_mode='r')
    n   = arr.shape[0]
    final_hog[idx:idx + n] = arr
    idx += n
    print(f'  chr{c}: {n:,} appended (total: {idx:,})', end='\r')

print(f'\n  All chromosomes concatenated: {idx:,} windows')

# ---------------------------------------------------------------------------
# Save final output
# ---------------------------------------------------------------------------
out_path = f'{out_prefix}_HOGfeatures_{suffix}.npy'
np.save(out_path, final_hog)
print(f'\nSaved: {out_path}  {final_hog.shape}  '
      f'({os.path.getsize(out_path)/1e9:.1f} GB)')

# Cleanup temp files
if not args.keepTmp:
    for c, p in valid:
        if p:
            os.remove(p)
            print(f'  Removed temp: {p}')

print('\nDone.')
