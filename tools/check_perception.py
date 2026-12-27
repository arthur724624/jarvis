"""Device-free OCR and detector smoke. Synthetic pixels in RAM, no capture."""
import base64, os, sys, time
from pathlib import Path
for k in list(os.environ):
    if k.startswith(('JARVIS_','ANTHROPIC_','GOOGLE_ROUTES_','OLLAMA_')):
        os.environ.pop(k)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server,vision
from PIL import Image,ImageDraw,ImageFont,ImageFilter
import io

def analyze(frame,op='ocr'):
    buf=io.BytesIO()
    frame.save(buf,format='PNG')
    start=time.monotonic()
    result=vision.handle(dict(op=op,image=base64.b64encode(buf.getvalue()).decode(),confirmed=True))
    print(op,'ms',round((time.monotonic()-start)*1000))
    return result

def run():
    image=Image.new('RGB',(960,460),'white')
    draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('arial.ttf',38)
    for i,line in enumerate(['PRIVATE MASK','Error C2045','Unit       Price','Book       125','open calculator']):
        draw.text((55,15+i*88),line,font=font,fill='black')
    draw.rectangle((0,0,960,75),fill='black')
    detected=analyze(image,'detect')
    assert all(0<=x<r<=960 and 0<=y<b<=460 for x,y,r,b in (obj['box'] for obj in detected['objects']))
    print('YOLOX synthetic boxes',len(detected['objects']))
    clean=analyze(image)['lines']
    words=' '.join(row['text'] for row in clean).lower()
    assert 'private' not in words and 'mask' not in words
    assert any(row['error'] for row in clean) and 'book' in words and '125' in words and 'calculator' in words
    blurred=analyze(image.filter(ImageFilter.GaussianBlur(16)))['lines']
    print('OCR lines',len(clean),'blurred',len(blurred))
    assert not any('private' in row['text'].lower() for row in blurred)

if __name__=='__main__':
    run()
