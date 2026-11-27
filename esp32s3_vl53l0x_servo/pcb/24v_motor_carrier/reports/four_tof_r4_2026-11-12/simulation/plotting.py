"""Local standalone waveform plotting; inherited algorithm, newly generated R4 data."""
import math, html
from pathlib import Path
CHARTS=Path(__file__).resolve().parent/"charts"

def nearest(rows, x):
    return min(rows, key=lambda row:abs(row[0]-x))


def sample(rows, maximum=1100):
    step = max(1, math.ceil(len(rows)/maximum))
    return rows[::step] + ([rows[-1]] if len(rows) > 1 else [])


def svg(name, title, series, xlabel, ylabel, hlines=(), xfactor=1, xmin=None, xmax=None):
    """Small standalone SVG plot; text and data remain portable and editable."""
    width, height = 1000, 530
    left, top, right, bottom = 90, 70, 35, 95
    points = [(row[0]*xfactor, row[index]) for _,rows,index,_ in series for row in rows]
    xlo = min(x for x,y in points) if xmin is None else xmin
    xhi = max(x for x,y in points) if xmax is None else xmax
    ys = [y for x,y in points if xlo <= x <= xhi] + [v for _,v,_ in hlines]
    ylo, yhi = min(ys), max(ys)
    span = max(1e-9, yhi-ylo)
    ylo -= span*.09
    yhi += span*.12
    def xy(x,y):
        return (left+(x-xlo)/(xhi-xlo)*(width-left-right),
                height-bottom-(y-ylo)/(yhi-ylo)*(height-top-bottom))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        '<g font-family="Arial,sans-serif" fill="#203847">',
        f'<text x="{left}" y="32" font-size="21">{html.escape(title)}</text>']
    for i in range(6):
        x = xlo+(xhi-xlo)*i/5
        px,py = xy(x,ylo)
        parts += [f'<line x1="{px:.2f}" x2="{px:.2f}" y1="{top}" y2="{height-bottom}" stroke="#e1e8ec"/>',
                  f'<text x="{px:.2f}" y="{height-bottom+24}" text-anchor="middle" font-size="13">{x:.3g}</text>']
        y = ylo+(yhi-ylo)*i/5
        px,py = xy(xlo,y)
        parts += [f'<line x1="{left}" x2="{width-right}" y1="{py:.2f}" y2="{py:.2f}" stroke="#e1e8ec"/>',
                  f'<text x="{left-10}" y="{py+5:.2f}" text-anchor="end" font-size="13">{y:.4g}</text>']
    for label,value,color in hlines:
        p1,p2 = xy(xlo,value),xy(xhi,value)
        parts += [f'<path d="M{p1[0]:.2f},{p1[1]:.2f} L{p2[0]:.2f},{p2[1]:.2f}" stroke="{color}" stroke-dasharray="7 5" fill="none"/>',
                  f'<text x="{width-right-4}" y="{p2[1]-5:.2f}" text-anchor="end" font-size="12" fill="{color}">{html.escape(label)}</text>']
    for label,rows,index,color in series:
        path = ' '.join(f'{xy(row[0]*xfactor,row[index])[0]:.2f},{xy(row[0]*xfactor,row[index])[1]:.2f}'
                        for row in sample(rows) if xlo <= row[0]*xfactor <= xhi)
        parts += [f'<polyline points="{path}" stroke="{color}" stroke-width="2.4" fill="none"/>']
    parts += [f'<text x="{(left+width-right)/2}" y="{height-36}" text-anchor="middle" font-size="15">{html.escape(xlabel)}</text>',
              f'<text x="22" y="{height/2}" transform="rotate(-90 22 {height/2})" text-anchor="middle" font-size="15">{html.escape(ylabel)}</text>']
    for i,(label,rows,index,color) in enumerate(series):
        xpos=left+(i%3)*290
        ypos=height-12+(i//3)*18
        parts += [f'<line x1="{xpos}" x2="{xpos+23}" y1="{ypos-4}" y2="{ypos-4}" stroke="{color}" stroke-width="3"/>',
                  f'<text x="{xpos+30}" y="{ypos}" font-size="12">{html.escape(label)}</text>']
    parts.append('</g></svg>')
    (CHARTS / (name + '.svg')).write_text('\n'.join(parts))


