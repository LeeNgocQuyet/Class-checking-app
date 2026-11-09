from pathlib import Path
import subprocess
import imageio_ffmpeg

from ...infrastructure import MediaProcessor


class ExistingMediaChunker:
    """Reuse the application's mono 16 kHz PCM16, 90-second FFmpeg workflow."""

    def __init__(self):
        self.processor = MediaProcessor()
        executable = imageio_ffmpeg.get_ffmpeg_exe()
        result = subprocess.run([executable, '-version'], capture_output=True, check=True,
                                text=True, encoding='utf-8', timeout=30,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.identity = {'adapter': 'MediaProcessor.chunks', 'version': 1,
                         'ffmpeg': result.stdout.splitlines()[0], 'sample_rate': 16000,
                         'channels': 1, 'sample_width': 2, 'chunk_seconds': 90}

    def chunks(self, source: Path, output_dir: Path) -> list[Path]:
        return self.processor.chunks(source, output_dir=output_dir)
