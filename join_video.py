import glob
import os
import subprocess


def validate_input_directory(input_dir: str) -> bool:
    """Validate that the input directory exists."""
    if not os.path.exists(input_dir):
        print(f"Error: Directory '{input_dir}' does not exist")
        return False
    return True


def get_sorted_ts_files(input_dir: str) -> list:
    """Get all .ts files from the input directory, sorted numerically."""
    ts_files = glob.glob(os.path.join(input_dir, "*.ts"))
    
    if not ts_files:
        print(f"No .ts files found in {input_dir}")
        return []
    
    # Sort files numerically
    ts_files.sort(key=lambda x: int(os.path.basename(x).split('.')[0]))
    return ts_files


def create_concat_file(input_dir: str, ts_files: list) -> str:
    """Create a concat file listing all .ts files."""
    concat_file = os.path.join(input_dir, "concat.txt")
    
    with open(concat_file, 'w', encoding='utf-8') as f:
        for ts_file in ts_files:
            # Use relative path from the concat file location
            relative_path = os.path.basename(ts_file)
            f.write(f"file '{relative_path}'\n")
    
    return concat_file


def build_ffmpeg_command(concat_file: str, output_file: str) -> list:
    """Build the ffmpeg command for joining video files."""
    concat_file_abs = os.path.abspath(concat_file)
    return [
        'ffmpeg',
        '-f', 'concat',
        '-safe', '0',
        '-i', concat_file_abs,
        '-c', 'copy',
        output_file,
        '-y'
    ]


def run_ffmpeg(ffmpeg_cmd: list, output_file: str) -> bool:
    """Run ffmpeg command and handle the result."""
    try:
        # Run ffmpeg from current directory
        result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            if os.path.exists(output_file):
                size_mb = os.path.getsize(output_file) / (1024*1024)
                print(f"📁 File size: {size_mb:.2f} MB")
            return True
        else:
            print(f"❌ ffmpeg failed with return code {result.returncode}")
            if result.stderr:
                print("Error output:")
                print(result.stderr)
            return False
            
    except FileNotFoundError:
        print("❌ Error: ffmpeg not found. Please install ffmpeg and make sure it's in your PATH.")
        print("   Download from: https://ffmpeg.org/download.html")
        return False
    except Exception as e:
        print(f"❌ Error running ffmpeg: {e}")
        return False


def cleanup_concat_file(concat_file: str):
    """Clean up the temporary concat file."""
    if os.path.exists(concat_file):
        os.remove(concat_file)


def join_video(input_dir: str, output_file: str):
    """Join video chunks into a single video file."""
    # Validate input directory
    if not validate_input_directory(input_dir):
        return
    
    # Get sorted .ts files
    ts_files = get_sorted_ts_files(input_dir)
    if not ts_files:
        return
    
    # Create concat file
    concat_file = create_concat_file(input_dir, ts_files)
    
    # Build and run ffmpeg command
    ffmpeg_cmd = build_ffmpeg_command(concat_file, output_file)
    success = run_ffmpeg(ffmpeg_cmd, output_file)
    
    # Clean up
    cleanup_concat_file(concat_file)
    
    return success