"""Render a 1-bit caption plane only on changes. No transcript cache on disk."""
import re
from PIL import Image, ImageDraw, ImageFont

_TOKEN = re.compile(r"[A-Za-z0-9'’.-]+|\n|[ \t]+|\S")


class Panel:
    def __init__(self):
        self.face = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',22,index=1)
        self.key = self.last = None
        self.lyrics = []
        self.clear()

    def clear(self):
        self.question = self.answer = ''
        self.since = self.duration = 0
        self.key = None

    def wrap(self, text):
        lines, row = [], ''
        for tok in _TOKEN.findall(text[:500]):
            if tok == '\n':
                if row.strip():
                    lines.append(row.strip())
                row = ''
                continue
            if not row and tok.isspace():
                continue
            if self.face.getlength(row + tok) <= 234:
                row += tok
                continue
            if row.strip():
                lines.append(row.strip())
                row = ''
            if tok.isspace():
                continue
            if self.face.getlength(tok) <= 234:
                row = tok
            else:
                for ch in tok:
                    if row and self.face.getlength(row + ch) > 234:
                        lines.append(row.strip())
                        row = ''
                    row += ch
        if row.strip():
            lines.append(row.strip())
        return lines

    def pixels(self, mode, now):
        content = self.lyrics if mode==7 else self.question if mode in (2,3) else self.answer if mode==4 else ''
        if not content:
            self.last = None
            self.key = None
            return '-'
        if self.key != (mode,content):
            self.key = (mode,content)
            self.since = now
            self.lines = content if mode==7 else self.wrap(content)
            self.widths = [self.face.getlength(line) for line in self.lines]
            self.last = None
        if not self.lines:
            return '-'
        age = now-self.since
        n = len(self.lines)
        if mode==7:
            start = 0
        elif mode==2:
            start = max(0,n-3)
        elif n<=2:
            start = -1
        else:
            seconds = self.duration if mode==4 else max(2,n*1.15)
            start = min(n-3,int(age*(n-2)/max(seconds,.5))) if mode==4 else int(age/1.2)%(n-2)
        offsets = []
        for idx in range(start,start+3):
            w = self.widths[idx] if 0<=idx<n else 0
            offsets.append(round((240-w)/2) if w<240 else -min(round(w-240),int(max(0,age-.3)*48)//6*6))
        if self.last == (start,offsets):
            return ''
        self.last = (start,offsets)
        img = Image.new('1',(240,96))
        draw = ImageDraw.Draw(img)
        for j,x in enumerate(offsets):
            if 0<=j+start<n:
                draw.text((x,16+j*32),self.lines[j+start],font=self.face,anchor='lm',fill=1)
        return img.tobytes().hex()
