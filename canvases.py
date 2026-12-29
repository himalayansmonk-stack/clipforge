"""Shared export contract for the API, saved edits and FFmpeg."""
CANVASES = {
    'landscape': ('16:9 — Landscape', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1'),
    'vertical_crop': ('9:16 — Fill phone screen (crop)', "crop=w='trunc(min(iw,ih*9/16)/2)*2':h='trunc(min(ih,iw*16/9)/2)*2':x='(iw-ow)/2':y='(ih-oh)/2',scale=1080:1920,setsar=1"),
    'vertical': ('9:16 — Keep full game frame (padding)', 'scale=1080:608:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x101018,setsar=1'),
    'square': ('1:1 — Square', 'scale=1080:1080:force_original_aspect_ratio=decrease,pad=1080:1080:(ow-iw)/2:(oh-ih)/2:color=0x101018,setsar=1'),
}
FORMAT_ERROR = 'Choose landscape, phone-filling vertical, padded vertical or square.'
