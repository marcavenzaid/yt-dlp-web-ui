"""yt-dlp plugin: merge separate video and audio streams into MP4 whenever MP4 can
hold both codecs, and leave yt-dlp's own container choice otherwise (usually MKV;
with --embed-thumbnail yt-dlp turns a WebM merge into MKV too).

yt-dlp picks the merge container from a cautious codec table that only allows
H.264/HEVC/AV1 with AAC in MP4, so H.264 + Opus or VP9 + AAC come out as MKV.
--merge-output-format mp4 forces MP4 for every merge but fails on codecs MP4
can't hold at all (VP8, Theora, Vorbis), and "mp4/mkv" uses the same cautious
table. This plugin checks the codecs itself: streams are still copied, never
re-encoded; only the container changes.

Runs after format selection and before the file is named and downloaded:
`--use-postprocessor PreferMP4:when=video` in yt-dlp.conf, loaded through
`--plugin-dirs plugins`. Does nothing when --merge-output-format is set, or for
single-file formats (nothing to merge).
"""

from yt_dlp.postprocessor.common import PostProcessor

# Codec names as yt-dlp reports them, cut at the first "." (avc1.64002A -> avc1).
# Every codec here can be stream-copied into MP4 by ffmpeg.
MP4_VIDEO_CODECS = {'avc1', 'avc3', 'h264', 'hev1', 'hvc1', 'hevc', 'h265', 'av01', 'av1', 'vp09', 'vp9'}
MP4_AUDIO_CODECS = {'mp4a', 'aac', 'opus', 'mp3', 'flac', 'ac-3', 'ac3', 'ec-3', 'eac3', 'alac'}


def _codec(name):
    return (name or 'unknown').split('.')[0].lower()


class PreferMP4PP(PostProcessor):
    def run(self, info):
        formats = info.get('requested_formats')
        if not formats or self.get_param('merge_output_format') or info.get('ext') == 'mp4':
            return [], info

        vcodecs = [_codec(f.get('vcodec')) for f in formats if f.get('vcodec') != 'none']
        acodecs = [_codec(f.get('acodec')) for f in formats if f.get('acodec') != 'none']
        if (vcodecs and all(c in MP4_VIDEO_CODECS for c in vcodecs)
                and all(c in MP4_AUDIO_CODECS for c in acodecs)):
            self.to_screen(f'{"+".join(vcodecs + acodecs)} fits in MP4; merging into mp4 instead of {info["ext"]}')
            info['ext'] = 'mp4'
        else:
            self.to_screen(f'{"+".join(vcodecs + acodecs)} does not fit in MP4; keeping {info["ext"]}')
        return [], info
