import argparse
import json
import math
import os
import re
import subprocess
import tempfile
import wave
from functools import cache, lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
TITLE = 'KITE - Two Experts Explain the System'
SIZE = (1280, 720)
RATE = 24000
TICK = RATE // 4
INK = '#eaf3ff'
FADE = '#9eb5cc'
TEAL = '#53e5cc'
GOLD = '#ffc583'
PANEL = '#101f32'
SPEAKERS = {'M': ('MAYA', 'Systems engineer', TEAL), 'J': ('JON', 'Data and ML engineer', GOLD)}


def load_story():
    chapters = []
    for line in (ROOT / 'scripts/kite_video_story.txt').read_text(encoding='utf-8').splitlines():
        if line.startswith('# '):
            num, title, subtitle, kind, items, ref = (x.strip() for x in line[2:].split('|'))
            chapters.append(dict(num=num, title=title, subtitle=subtitle, kind=kind,
                                 items=items.split(';'), ref=ref, turns=[]))
        elif line:
            speaker, text = line.split(' | ', 1)
            chapters[-1]['turns'].append((speaker, text.split(' ~ ')))
    return chapters


@cache
def font(size, face='segoeui'):
    return ImageFont.truetype(str(Path(os.environ['WINDIR']) / 'Fonts' / f'{face}.ttf'), size)


def wrap(text, size, width, face='segoeui'):
    f = font(size, face)
    lines = ['']
    for word in text.split():
        line = (lines[-1] + ' ' + word).strip()
        if f.getlength(line) > width and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = line
    if any(f.getlength(line) > width for line in lines):
        raise ValueError(f'Text is too wide: {text}')
    return '\n'.join(lines)


def label(d, xy, text, size=24, color=INK, face='segoeui', anchor=None):
    d.text(xy, text, font=font(size, face), fill=color, anchor=anchor, spacing=5)


def card(d, box, fill=PANEL, outline='#263d56', radius=16):
    d.rounded_rectangle(box, radius, fill=fill, outline=outline, width=1)


def arrow(d, x, y, end, color):
    d.line((x, y, end, y), fill=color, width=3)
    d.line((end - 8, y - 7, end, y, end - 8, y + 7), fill=color, width=3)


@lru_cache(maxsize=8)
def screenshot(prefix):
    directory = ROOT / 'frontend/test-results/live'
    matches = sorted(directory.glob(f'*/{prefix}-*.png'))
    if not matches:
        raise FileNotFoundError(f'Missing synthetic browser capture {prefix} in {directory}')
    with Image.open(matches[0]) as im:
        return im.convert('RGB')


def draw_slide(chapter, segment, chapter_length, speaker, caption):
    im = Image.new('RGB', SIZE, '#091524')
    d = ImageDraw.Draw(im)
    for y in range(12, 610, 36):
        d.line((0, y, 1280, y), fill='#101e2e')
    for x in range(10, 1280, 36):
        d.line((x, 0, x, 610), fill='#101e2e')
    d.rectangle((0, 0, 1280, 5), fill='#243750')
    d.rectangle((0, 0, round(1280 * int(chapter['num']) / 15), 5), fill=TEAL)
    kind, items = chapter['kind'], chapter['items']
    topic = {'shot': 'RECORDED UI', 'tools': 'EVIDENCE REGISTRY', 'math': 'WORKED EXAMPLE',
             'bars': 'WORKED EXAMPLE', 'flow': 'SYSTEM WALKTHROUGH', 'stack': 'DATA LINEAGE'}[kind]
    label(d, (48, 24), f'KITE   /   CHAPTER {chapter["num"]}', 19, TEAL, 'segoeuib')
    label(d, (1232, 25), topic, 17, FADE, 'segoeuib', 'ra')
    label(d, (46, 55), chapter['title'], 48, INK, 'segoeuib')
    label(d, (49, 123), chapter['subtitle'], 25, FADE)
    speaker_name, role, accent = SPEAKERS[speaker]
    if kind == 'shot':
        prefix, *notes = items
        grab = screenshot(prefix)
        if grab.width < 1060 or grab.height < 615:
            raise ValueError(f'Unexpected test capture size {grab.size}')
        if prefix in {'03', '04', '05'} and segment >= chapter_length // 2:
            x, y = {'03': (205, 600), '04': (205, 490), '05': (205, 560)}[prefix]
            crop = grab.crop((x, y, x + 1060, y + 560))
            mode = 'DETAIL CROP'
        else:
            crop = grab.crop((0, 0, grab.width, 680))
            mode = 'PAGE OVERVIEW'
        card(d, (47, 178, 864, 601))
        thumb = ImageOps.contain(crop, (812, 394), Image.Resampling.LANCZOS)
        im.paste(thumb, (48 + (815 - thumb.width) // 2, 201))
        label(d, (64, 180), f'ISOLATED BROWSER TEST   /   SYNTHETIC DATA   /   {mode}', 15, TEAL, 'segoeuib')
        for i, note in enumerate(notes):
            y = 204 + i * 116
            card(d, (882, y, 1233, y + 101))
            label(d, (900, y + 12), f'0{i + 1}', 17, TEAL, 'segoeuib')
            label(d, (900, y + 36), wrap(note, 20, 308), 20)
    elif kind == 'flow':
        width = 254 if len(items) == 4 else 333
        gap = 39
        start = (1280 - (len(items) * width + (len(items) - 1) * gap)) // 2
        for i, item in enumerate(items):
            x = start + i * (width + gap)
            card(d, (x, 244, x + width, 465))
            d.ellipse((x + 23, 268, x + 67, 312), fill='#1c3b4a')
            label(d, (x + 45, 290), f'{i + 1:02}', 18, TEAL, 'segoeuib', 'mm')
            label(d, (x + 23, 347), wrap(item, 31, width - 45, 'segoeuib'), 31, INK, 'segoeuib')
            if i < len(items) - 1:
                arrow(d, x + width + 8, 354, x + width + 30, TEAL)
    elif kind in {'stack', 'tools'}:
        height = 91 if len(items) == 4 else 112
        top = 193 if len(items) == 4 else 206
        notes = {
            'get_signal_details': 'Anchor record / 1 item',
            'search_local_signals': 'Same area + category / 48 hours / up to 3',
            'get_weather_context': 'Stored estimate / prior 6 hours / up to 1',
            'get_nearby_critical_facilities': 'Mapped context / within 5 km / up to 3',
            'find_related_incidents': 'Cluster containing eligible anchor / up to 1',
            'get_anomaly_analysis': 'Check historical counts / up to 1',
            'create_intelligence_brief': 'Cited synthesis + optional classification / up to 1',
        }
        speech = caption.lower().split('.', 1)[0]
        for i, item in enumerate(items):
            title, text = (item, notes[item]) if kind == 'tools' else item.split(' / ', 1)
            n = i + (5 if chapter['num'] == '11' else 1)
            hot = title.replace('_', ' ') in speech or title.lower() in speech
            y = top + i * (height + 10)
            card(d, (53, y, 1227, y + height), fill='#18344a' if hot else PANEL,
                 outline=TEAL if hot else '#263d56')
            label(d, (78, y + 20), f'{n:02d}', 22, TEAL, 'segoeuib')
            face = 'consolab' if kind == 'tools' else 'segoeuib'
            label(d, (145, y + 12), title, 29, INK, face)
            label(d, (147, y + 51), text, 21, FADE)
    elif kind == 'math':
        card(d, (51, 210, 685, 553))
        label(d, (80, 241), 'CATEGORY DECISION', 19, TEAL, 'segoeuib')
        label(d, (80, 287), items[0], 66, INK, 'consolab')
        label(d, (83, 388), f'Return: {items[1]}', 40, GOLD, 'segoeuib')
        label(d, (84, 464), 'Score < threshold; no verification implied.', 23, FADE)
        card(d, (706, 210, 1229, 553))
        label(d, (735, 241), 'INVENTED HOLDOUT EXAMPLE', 19, TEAL, 'segoeuib')
        label(d, (735, 305), items[2], 29, INK, 'segoeuib')
        label(d, (735, 371), items[3], 29, INK, 'segoeuib')
        label(d, (735, 458), 'Report acceptance and accuracy together.', 22, FADE)
    else:
        card(d, (51, 190, 1229, 575))
        label(d, (77, 213), 'ILLUSTRATIVE COUNTS   /   NOT A COMPLETE HISTORY', 19, TEAL, 'segoeuib')
        label(d, (1195, 215), 'Past sample vs. current', 19, FADE, 'segoeui', 'ra')
        values = [int(v) for v in items[0].split(',')]
        baseline = 494
        d.line((99, baseline, 1181, baseline), fill='#61778d', width=2)
        d.line((99, baseline - 14 * 14, 1181, baseline - 14 * 14), fill='#61778d', width=1)
        for i, value in enumerate(values):
            x = 134 + 117 * i
            color = GOLD if i == len(values) - 1 else TEAL
            d.rounded_rectangle((x, baseline - value * 14, x + 65, baseline), 5, fill=color)
            label(d, (x + 32, baseline - value * 14 - 14), str(value), 20, INK, 'segoeuib', 'mm')
        label(d, (99, 520), items[1], 23, FADE)
        label(d, (1178, 520), items[2], 23, GOLD, 'segoeuib', 'ra')
    label(d, (49, 610), chapter['ref'], 14, FADE, 'consola')
    label(d, (1232, 611), f'{segment + 1:02} / {chapter_length:02}', 14, FADE, 'consola', 'ra')
    d.rectangle((0, 635, 1280, 720), fill='#070d16')
    d.rectangle((0, 635, 1280, 637), fill=accent)
    label(d, (47, 651), speaker_name, 19, accent, 'segoeuib')
    label(d, (47, 678), role, 15, FADE)
    size = 23
    lines = wrap(caption, size, 985)
    if lines.count('\n') > 1:
        size = 21
        lines = wrap(caption, size, 985)
    if lines.count('\n') > 2:
        raise ValueError(f'Caption overflow: {caption}')
    label(d, (231, 641 if lines.count('\n') == 2 else 646 if '\n' in lines else 663), lines, size)
    return im


def synthesize(directory, entries, rate):
    spec = [{'speaker': speaker, 'text': text} for speaker, text in entries]
    (directory / 'speech.json').write_text(json.dumps(spec, ensure_ascii=True), encoding='ascii')
    ps = r'''
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$spec = Get-Content -Raw -LiteralPath 'speech.json' | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name })
if ($voices.Count -eq 0) { throw 'No enabled SAPI voice' }
$mapping = @{ M = $voices[0]; J = $voices[0] }
if ($voices -contains 'Microsoft Zira Desktop') { $mapping.M = 'Microsoft Zira Desktop' }
$alternate = @($voices | Where-Object { $_ -ne $mapping.M })
if ($alternate.Count -gt 0) { $mapping.J = $alternate[0] }
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(24000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
Write-Output ('Narration voices: ' + $mapping.M + ' / ' + $mapping.J)
try {
    for ($i = 0; $i -lt $spec.Count; $i++) {
        $entry = $spec[$i]
        $synth.SelectVoice($mapping[$entry.speaker])
        $synth.Rate = RATE_VALUE
        if ($voices.Count -eq 1 -and $entry.speaker -eq 'J') { $synth.Rate = RATE_VALUE - 2 }
        $synth.SetOutputToWaveFile(('speech-{0:000}.wav' -f $i), $format)
        $synth.Speak([string]$entry.text)
        $synth.SetOutputToNull()
    }
} finally { $synth.Dispose() }
'''.replace('RATE_VALUE', str(rate))
    (directory / 'narrate.ps1').write_text(ps, encoding='ascii')
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', 'narrate.ps1'], cwd=directory, check=True)


def timestamp(ticks, separator=','):
    ms = ticks * 250
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}'


def render(directory, downloads, chapters, rate):
    entries = [(speaker, text) for ch in chapters for speaker, parts in ch['turns'] for text in parts]
    synthesize(directory, entries, rate)
    sequence = ['ffconcat version 1.0']
    meta = [';FFMETADATA1', f'title={TITLE}', 'artist=KITE project walkthrough']
    transcript = [f'# {TITLE}', '', 'Maya (systems engineering) and Jon (data and ML) are scripted expert roles, voiced locally by Windows SAPI. Browser captures are from the isolated synthetic Playwright test.', '', '## Chapters', '']
    dialogue = []
    captions = []
    total = idx = 0
    print('Building illustrated frames, sample-aligned narration, and captions...', flush=True)
    with wave.open(str(directory / 'narration.wav'), 'wb') as audio:
        audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        for chapter in chapters:
            start = total
            clip_count = sum(len(parts) for _, parts in chapter['turns'])
            heading = f'{chapter["num"]}. {chapter["title"]}'
            stamp = timestamp(start, '.')[3:8]
            transcript.append(f'- **{stamp}** {heading}')
            dialogue.extend(['', f'## {stamp} — {heading}', '', f'Source anchors: `{chapter["ref"].replace(" / ", "`, `")}`', ''])
            j = 0
            for speaker, parts in chapter['turns']:
                name = SPEAKERS[speaker][0].title()
                dialogue.extend([f'**{name}:** {" ".join(parts)}', ''])
                for part, text in enumerate(parts):
                    with wave.open(str(directory / f'speech-{idx:03}.wav'), 'rb') as w:
                        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                            raise ValueError(f'Unexpected SAPI audio format for clip {idx}')
                        spoken = w.readframes(w.getnframes())
                    samples = memoryview(spoken).cast('h')
                    if len(samples) <= RATE // 4 or max(abs(v) for v in samples) < 800:
                        raise ValueError(f'Quiet or empty SAPI audio in clip {idx}')
                    pause = .1 if part + 1 < len(parts) else (.45 if j + 1 < clip_count else .85)
                    ticks = math.ceil((len(samples) + round(RATE * pause)) / TICK)
                    audio.writeframesraw(spoken)
                    audio.writeframesraw(b'\0' * (2 * (ticks * TICK - len(samples))))
                    frame = f'frame-{idx:03}.png'
                    draw_slide(chapter, j, clip_count, speaker, text).save(directory / frame, compress_level=2)
                    sequence.extend([f"file '{frame}'", 'option framerate 4', f'duration {ticks / 4:.2f}'])
                    cc = wrap(f'{name}: {text}', 22, 920)
                    captions.extend([str(idx + 1), f'{timestamp(total)} --> {timestamp(total + ticks)}', cc, ''])
                    total += ticks
                    idx += 1
                    j += 1
            meta.extend(['[CHAPTER]', 'TIMEBASE=1/1000', f'START={start * 250}',
                         f'END={total * 250}', f'title={heading}'])
    sequence.extend([f"file '{frame}'", 'option framerate 4'])
    (directory / 'slides.ffconcat').write_text('\n'.join(sequence) + '\n', encoding='ascii')
    (directory / 'captions.srt').write_text('\n'.join(captions), encoding='utf-8')
    (directory / 'chapters.ffmeta').write_text('\n'.join(meta) + '\n', encoding='utf-8')
    print(f'Encoding {idx} captioned scenes, {timestamp(total)} ...', flush=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    output = downloads / f'{TITLE}.mp4'
    staged = directory / 'kite.mp4'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'warning', '-y', '-f', 'concat', '-safe', '0',
                    '-i', 'slides.ffconcat', '-i', 'narration.wav', '-i', 'captions.srt', '-i', 'chapters.ffmeta',
                    '-map', '0:v', '-map', '1:a', '-map', '2:s', '-map_metadata', '3', '-map_chapters', '3',
                    '-vf', 'fps=12,format=yuv420p', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '19',
                    '-tune', 'stillimage', '-threads', '4', '-c:a', 'aac', '-b:a', '96k', '-c:s', 'mov_text',
                    '-metadata:s:s:0', 'language=eng', '-metadata:s:s:0', 'title=English captions',
                    '-disposition:s:0', '0', '-t', f'{total / 4:.2f}', '-movflags', '+faststart', str(staged)],
                   cwd=directory, check=True)
    status = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-i', str(staged), '-map', '0:v:0',
                             '-map', '0:a:0', '-af', 'silencedetect=n=-45dB:d=2,volumedetect', '-f', 'null', '-'],
                            capture_output=True, text=True, check=True).stderr
    match = re.search(r'mean_volume: ([\d.-]+) dB', status)
    required = ('Video: h264', 'Audio: aac', 'Subtitle: mov_text', '1280x720', '12 fps', f'Duration: {timestamp(total)[:-1].replace(",", ".")}')
    if not match or not -38 < float(match[1]) < -5 or any(x not in status for x in required):
        raise RuntimeError(status)
    recovered = subprocess.run([ffmpeg, '-v', 'error', '-i', str(staged), '-map', '0:s:0', '-f', 'srt', '-'],
                               check=True, capture_output=True, encoding='utf-8').stdout
    if recovered.split() != '\n'.join(captions).split():
        raise RuntimeError('Extracted English captions do not match the provided track')
    chapter_lines = [line for line in status.split('Output #', 1)[0].splitlines()
                     if re.match(r'\s*Chapter #', line)]
    if len(chapter_lines) != len(chapters):
        raise RuntimeError(f'Expected {len(chapters)} chapters, got {len(chapter_lines)}')
    for line in status.splitlines():
        if any(x in line for x in ('Duration:', 'Stream #0:', 'mean_volume:', 'max_volume:', 'silence_duration:')):
            print(line.strip())
    staged.replace(output)
    transcript_path = downloads / f'{TITLE} - Transcript.md'
    transcript_path.write_text('\n'.join(transcript + dialogue), encoding='utf-8')
    print(f'Verified {idx} subtitle cues, {len(chapters)} chapters, and {idx} non-silent narration segments.')
    print(output)
    print(transcript_path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--downloads', type=Path, default=Path.home() / 'Downloads')
    parser.add_argument('--scratch', type=Path, default=Path(tempfile.gettempdir()) / 'opencode')
    parser.add_argument('--rate', type=int, choices=range(-4, 5), default=2)
    parser.add_argument('--preflight', action='store_true')
    args = parser.parse_args()
    if not args.downloads.is_dir() or not args.scratch.is_dir():
        raise FileNotFoundError('Downloads and scratch parent directories must already exist')
    chapters = load_story()
    registry = (ROOT / 'backend/app/agent.py').read_text(encoding='utf-8')
    tool_names = re.findall(r'ToolSpec\(\s*"([a-z_]+)"', registry)
    assert [item for ch in chapters if ch['kind'] == 'tools' for item in ch['items']] == tool_names
    assert len(chapters) == 15 and len(tool_names) == 7
    if args.preflight:
        for ch in chapters:
            segments = [(s, p) for s, parts in ch['turns'] for p in parts]
            for i, (s, p) in enumerate(segments):
                draw_slide(ch, i, len(segments), s, p)
        print(f'Preflight passed: {len(chapters)} chapters, {screenshot.cache_info().currsize} UI captures, '
              f'{sum(len(p.split()) for ch in chapters for _, parts in ch["turns"] for p in parts)} words.')
        return
    with tempfile.TemporaryDirectory(prefix='kite-video-', dir=args.scratch) as scratch:
        render(Path(scratch), args.downloads, chapters, args.rate)


if __name__ == '__main__':
    main()
