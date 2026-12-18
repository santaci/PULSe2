import argparse
import subprocess
import sys
import os

# Child scripts are looked up next to this wrapper, whatever the current directory is.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# store_true flags that the child scripts define with a double dash
DOUBLE_DASH_FLAGS = {'noSingletonFilter'}


def run_script(script_name, args_dict):
    """
    Executes a script with a list of arguments.
    This helper function correctly formats the arguments with their flags:
      - None / False  -> argument is left out
      - True          -> bare flag (e.g. --noSingletonFilter)
      - list / tuple  -> flag followed by all of its values (e.g. -nums 1 2 3)
    """
    script_path = os.path.join(SCRIPT_DIR, script_name)
    if not os.path.exists(script_path):
        print(f"Error: The script '{script_name}' was not found next to PULSe2.py "
              f"({SCRIPT_DIR}).", file=sys.stderr)
        sys.exit(1)

    # Start with the python executable and the script name
    command = [sys.executable, script_path]

    # Iterate through the dictionary and add flags and values to the command list
    for key, value in args_dict.items():
        if value is None or value is False:
            continue
        command.append(f'--{key}' if key in DOUBLE_DASH_FLAGS else f'-{key}')
        if value is True:
            continue
        if isinstance(value, (list, tuple)):
            command.extend(str(v) for v in value)
        else:
            command.append(str(value))

    # Run the command and handle potential errors
    try:
        subprocess.run(command, check=True)
    except FileNotFoundError:
        print(f"Error: The script '{script_name}' was not found. Please ensure it is in the same directory.", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"Error: The script '{script_name}' exited with code {e.returncode}.", file=sys.stderr)
        sys.exit(e.returncode)


def main():
    """Main function to parse arguments and dispatch to the correct script."""
    parser = argparse.ArgumentParser(description='Wrapper for different modes')

    # Define all possible arguments for all modes
    parser.add_argument('-mode', type=str, required=True, help='Mode of operation')

    # --- image generation (modes: image_gen_ms, image_gen_vcf) ---
    parser.add_argument('-pref', type=str, help='File prefix (mode: image_gen_ms)')
    parser.add_argument('-nHap', type=int, help='Number of haplotypes (modes: image_gen_ms, image_gen_vcf)')
    parser.add_argument('-subFolder', type=str, help='Subfolder name inside Datasets (mode: image_gen_ms)')
    parser.add_argument('-n', type=int, help='Number of files to use, with -start (mode: image_gen_ms)')
    parser.add_argument('-start', type=int, help='Start number of files, used with -n (mode: image_gen_ms)')
    parser.add_argument('-numFile', type=str, help='Text file with one file number per line (mode: image_gen_ms)')
    parser.add_argument('-nums', type=int, nargs='+', help='Explicit list of file numbers (mode: image_gen_ms)')
    parser.add_argument('-out', type=str, help='Output name: file name inside Image_datasets for image_gen_ms, '
                                               'output prefix (with folder) for image_gen_vcf, '
                                               'output prefix for genome-wide HOG')
    parser.add_argument('-imageType', type=str, choices=['mlg', 'hap'],
                        help="Image type: 'mlg' (diploid MLG, default in the scripts) or 'hap' (haplotype) "
                             "(modes: image_gen_ms, image_gen_vcf). Simulated and empirical images must use the same type.")
    parser.add_argument('-nProc', type=int, help='Number of parallel workers (modes: image_gen_ms, image_gen_vcf, HOG, train)')

    parser.add_argument('-fileNameVCF', type=str, help='VCF file, bgzipped + tabix indexed (mode: image_gen_vcf)')
    parser.add_argument('-chromName', type=str, help='Chromosome name for the VCF region query, e.g. chr2 (mode: image_gen_vcf)')
    parser.add_argument('-stride', type=int, help='Outer window stride in SNPs (mode: image_gen_vcf)')
    parser.add_argument('-winSNPs', type=int, help='Outer window size in SNPs (mode: image_gen_vcf)')
    parser.add_argument('--noSingletonFilter', action='store_true', help='Do not remove singleton sites (mode: image_gen_vcf)')

    # --- HOG ---
    parser.add_argument('-fileName', type=str, help='Image filename prefix: a single image set Image_datasets/<fileName>.npy/.npz (mode: HOG)')
    parser.add_argument('-pipeline', type=str, choices=['P1', 'P2'], help='P1 or P2 (modes: HOG, train, calibrate)')
    parser.add_argument('-chroms', type=str, nargs='+', help='Chromosome names for genome-wide HOG (mode: HOG; default 1 3..22)')
    parser.add_argument('-imgPref', type=str, help='Path prefix before the chromosome name (mode: HOG, genome-wide)')
    parser.add_argument('-imgSuf', type=str, help='Suffix after the chromosome name, e.g. _mlg or _hap (mode: HOG, genome-wide)')
    parser.add_argument('-keepTmp', action='store_true', help='Keep per-chromosome temp HOG files (mode: HOG, genome-wide)')

    # --- train / calibrate ---
    parser.add_argument('-u', type=int, help='Number of samples on the unlabeled set (mode: train)')
    parser.add_argument('-l', type=int, help='Number of samples on the labeled set (mode: train)')
    parser.add_argument('-lp', type=str, help='Labeled positive filename prefix (mode: train)')
    parser.add_argument('-testcase', type=int, choices=[0, 1], help='0: simulated unlabeled set, 1: empirical unlabeled set (mode: train, calibrate)')
    parser.add_argument('-testname', type=str, help='Test name (mode: train, calibrate)')
    parser.add_argument('--p', type=int, help='Percentage of positives in the unlabeled set (mode: train)(testcase 0 only)')
    parser.add_argument('--up', type=str, help='Unlabeled positive filename prefix (mode: train)(testcase 0 only)')
    parser.add_argument('--un', type=str, help='Unlabeled negative filename prefix (mode: train)(testcase 0 only)')
    parser.add_argument('--emp', type=str, help='Empirical filename (mode: train)(testcase 1 only)')
    parser.add_argument('-C', type=float, help='C value required by train.py (mode: train)(testcase 1 only)')
    parser.add_argument('-L1', type=float, help='L1 ratio required by train.py (mode: train)(testcase 1 only)')
    parser.add_argument('-seed', type=int, help='Random seed (mode: train)')
    parser.add_argument('-predBatch', type=int, help='Batch size for prediction (mode: train)')
    parser.add_argument('-fillChunk', type=int, help='Chunk size for filling the training matrix (mode: train)')

    parser.add_argument('-T', type=float, help='Calibration threshold (mode: calibrate)')

    all_args = ['pref', 'nHap', 'subFolder', 'n', 'start', 'numFile', 'nums', 'out', 'imageType', 'nProc',
                'fileNameVCF', 'chromName', 'stride', 'winSNPs', 'noSingletonFilter',
                'fileName', 'pipeline', 'chroms', 'imgPref', 'imgSuf', 'keepTmp',
                'u', 'l', 'lp', 'testcase', 'testname', 'p', 'up', 'un', 'emp',
                'C', 'L1', 'seed', 'predBatch', 'fillChunk', 'T']

    args = parser.parse_args()
    mode = args.mode

    # A dictionary to hold the arguments we will pass to the child script.
    script_args = {}

    # Validate arguments for each mode.
    # required_args must be given; optional_args may be given; everything else is invalid.
    optional_args = []
    if mode == 'image_gen_ms':
        required_args = ['pref', 'nHap', 'subFolder', 'out']
        optional_args = ['imageType', 'nProc', 'n', 'start', 'numFile', 'nums']
        # exactly one way of choosing the files
        chosen = [a for a in ('n', 'numFile', 'nums') if getattr(args, a) is not None]
        if len(chosen) != 1:
            print("Error: image_gen_ms needs exactly one of -n (with optional -start), -numFile or -nums.")
            sys.exit(1)
        if args.start is not None and args.n is None:
            print("Error: -start can only be used together with -n.")
            sys.exit(1)
    elif mode == 'HOG':
        required_args = ['pipeline']
        optional_args = ['fileName', 'nProc', 'chroms', 'imgPref', 'imgSuf', 'out', 'keepTmp']
        if args.fileName is not None:
            bad = [a for a in ('chroms', 'imgPref', 'imgSuf') if getattr(args, a) is not None]
            if bad:
                print(f"Error: {' '.join(bad)} cannot be combined with -fileName "
                      f"(-fileName is a single image set; the others are for genome-wide HOG).")
                sys.exit(1)
    elif mode == 'train':
        required_args = ['u', 'l', 'lp', 'pipeline', 'testcase', 'testname']
        optional_args = ['nProc', 'seed', 'predBatch', 'fillChunk']

        if args.testcase == 0:
            if args.p is None or args.up is None or args.un is None:
                print(f"Error: Missing required arguments for 'train' mode with testcase 0: --p, --up and --un are required.")
                sys.exit(1)
            required_args.extend(['p', 'up', 'un'])
        elif args.testcase == 1:
            if args.emp is None or args.C is None or args.L1 is None:
                print(f"Error: Missing required arguments for 'train' mode with testcase 1: --emp, -C and -L1 required.")
                sys.exit(1)
            required_args.extend(['emp', 'C', 'L1'])
        else:
            print(f"Error: Invalid value for -testcase. Must be 0 or 1.")
            sys.exit(1)
    elif mode == 'calibrate':
        required_args = ['testname', 'pipeline', 'testcase', 'T']
    elif mode == 'image_gen_vcf':
        required_args = ['fileNameVCF', 'out', 'nHap']
        optional_args = ['imageType', 'chromName', 'stride', 'winSNPs', 'nProc', 'noSingletonFilter']
    elif mode == 'preprocess_vcf':
        print("Error: mode 'preprocess_vcf' is no longer used. 'image_gen_vcf' now reads the VCF directly "
              "(-fileNameVCF) and writes the images; no intermediate files are needed.")
        sys.exit(1)
    else:
        print(f"Error: Mode '{mode}' is invalid")
        sys.exit(1)

    invalid_args = [a for a in all_args if a not in required_args and a not in optional_args]

    # Check for missing required arguments
    missing_args = [arg for arg in required_args if getattr(args, arg) is None]
    if missing_args:
        print(f"Error: Missing required arguments for '{mode}' mode: {', '.join(missing_args)}")
        sys.exit(1)

    # Check for invalid arguments
    invalid_args_provided = [arg for arg in invalid_args if getattr(args, arg) not in (None, False)]
    if invalid_args_provided:
        print(f"Error: {' '.join(invalid_args_provided)} is/are invalid for '{mode}' mode")
        sys.exit(1)

    # Populate the script_args dictionary with the given arguments
    for arg in required_args + optional_args:
        value = getattr(args, arg)
        if value is not None and value is not False:
            script_args[arg] = value

    # HOG on a single image set: map -fileName onto the genome-wide HOG.py interface.
    # Reads Image_datasets/<fileName>.npy (or .npz) and writes
    # HOG_datasets/<fileName>_HOGfeatures_<suffix>.npy, which train.py loads by prefix.
    if mode == 'HOG' and args.fileName is not None:
        script_args.pop('fileName')
        script_args['imgPref'] = 'Image_datasets/'
        script_args['chroms'] = [args.fileName]
        script_args['imgSuf'] = ''
        if 'out' not in script_args:
            script_args['out'] = f'HOG_datasets/{args.fileName}'

    # Map modes to their respective scripts
    script_mapping = {
        'image_gen_ms': 'image_gen_ms.py',
        'train': 'train.py',
        'image_gen_vcf': 'image_gen_vcf.py',
        'HOG': 'HOG.py',
        'calibrate': 'calibrate.py'
    }

    if mode in script_mapping:
        script_name = script_mapping[mode]
        run_script(script_name, script_args)
    else:
        print(f"Error: Mode '{mode}' is invalid")
        sys.exit(1)

if __name__ == '__main__':
    main()
