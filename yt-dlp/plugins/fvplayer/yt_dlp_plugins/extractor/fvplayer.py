"""yt-dlp plugin: videos embedded with FV Player (the "FV Flowplayer Video Player"
WordPress plugin; its player has the class "freedomplayer" or "flowplayer").

FV Player keeps the video's sources as JSON in the player's data-item attribute
instead of in a <video><source> tag, so yt-dlp's generic extractor finds no video
and reports "Unsupported URL". The generic extractor asks every extractor for
embeds in pages it doesn't recognise; this one answers by reading data-item.

Loaded through `--plugin-dirs plugins` in yt-dlp.conf.
"""

import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import determine_ext, extract_attributes, mimetype2ext, traverse_obj, urljoin

# An opening <div> tag; quoted attribute values may contain ">".
_DIV_TAG_RE = re.compile(r'<div\b(?:[^>"\']|"[^"]*"|\'[^\']*\')*>')
_PLAYER_CLASS_RE = re.compile(r'\b(?:freedomplayer|flowplayer)\b')


class FVPlayerEmbedIE(InfoExtractor):
    IE_NAME = 'fvplayer:embed'
    IE_DESC = 'FV Player (WordPress) embeds'
    _VALID_URL = False

    def _extract_from_webpage(self, url, webpage):
        video_id = self._generic_id(url)
        players = []
        for tag in _DIV_TAG_RE.findall(webpage):
            if 'data-item' not in tag:
                continue
            attrs = extract_attributes(tag)  # also decodes &quot; etc.
            if _PLAYER_CLASS_RE.search(attrs.get('class') or ''):
                item = self._parse_json(attrs.get('data-item') or '', video_id, fatal=False)
                if isinstance(item, dict):
                    players.append(item)

        for n, item in enumerate(players, 1):
            entry_id = video_id if len(players) == 1 else f'{video_id}-{n}'
            formats = self._formats(url, item, entry_id)
            if not formats:
                continue
            entry = {
                'formats': formats,
                'thumbnail': urljoin(url, item.get('splash')),
                'http_headers': {'Referer': url},
            }
            if len(players) > 1:
                # A single player takes its id and title from the page instead.
                entry.update({'id': entry_id, 'title': f'{video_id} {n}'})
            yield entry

    def _formats(self, url, item, video_id):
        formats = []
        for src in traverse_obj(item, ('sources', ..., {dict})):
            src_url = urljoin(url, src.get('src'))
            if not src_url:
                continue
            ext = mimetype2ext(src.get('type')) or determine_ext(src_url)
            if ext == 'm3u8':
                formats.extend(self._extract_m3u8_formats(
                    src_url, video_id, 'mp4', m3u8_id='hls', fatal=False))
            elif ext == 'mpd':
                formats.extend(self._extract_mpd_formats(src_url, video_id, mpd_id='dash', fatal=False))
            else:
                formats.append({'url': src_url, 'ext': ext})
        return formats
