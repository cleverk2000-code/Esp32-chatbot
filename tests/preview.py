import sys
from ariya.display import Panel
for text in ('구름은 어떻게','구름은 어떻게 생겨요?', '하늘에서 작은\n물방울이 모이면\n구름이 돼요!'):
    p=Panel()
    p.question=text
    sys.stdout.buffer.write(bytes.fromhex(p.pixels(2,1)))
