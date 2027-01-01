# Ariya BOX · 0.3.0

Waveshare ESP32-S3-Touch-LCD-1.85C-BOX용 ESPHome 펌웨어와 Home Assistant 로컬 앱입니다. 실제 기기 투입 전 개발판입니다.

## 설치

1. [제조사 안내](https://docs.waveshare.com/ESP32-S3-Touch-LCD-1.85C)에서 기판 버전을 확인합니다. 원통형 케이스만 보고 버전을 정할 수 없습니다. Rev2.0은 v2.yaml, PCM5101과 단일 MEMS 마이크가 있는 V1은 v1.yaml입니다. 버전마다 GPIO2와 GPIO15의 기능이 다릅니다.
2. 저장소 루트에서 다음 명령으로 로컬 Wi-Fi와 무작위 키를 준비합니다. 출력되는 연결 암호는 개인적으로 보관합니다. 아래 명령은 Rev2.0 기준입니다. V1은 파일명만 바꿉니다. USB를 연결하고 실행하면 설치할 포트를 선택할 수 있습니다.

```sh
python -m pip install esphome==2026.12.3
python firmware/prepare.py
esphome run firmware/v2.yaml
```

3. HA의 ESPHome 통합에 ariya-box.local과 firmware/secrets.yaml의 api_key를 등록합니다. 볼륨, 화면 밝기, 호출 듣기, 말 걸기 엔티티가 생깁니다. 초기 음량은 32%, 마이크는 꺼짐입니다. 기기 주소가 해석되지 않으면 고정 IP를 사용합니다.
4. HA OS 앱 스토어의 저장소에 https://github.com/cleverk2000-code/Esp32-chatbot 를 추가해 Ariya BOX를 설치합니다. device, api_key, token을 입력합니다. token은 2번의 연결 암호입니다. 태블릿이 신뢰하는 서버 인증서와 키를 HA /ssl에 두고 cert, key에 파일명을 지정합니다. NAS에만 인증서가 있으면 HA 쪽 인증서 설정이 추가로 필요합니다. 8765 포트는 LAN 내 태블릿용이며 외부에 개방하지 않습니다.
5. [Y700 Voice 개발 브랜치](https://github.com/cleverk2000-code/y700-voice-ha-apk/tree/feature/ariya-185c-box)의 앱이 필요합니다. 기존 설치본에 덮어쓰려면 동일한 서명이 필요합니다. 일반 질문 카드에서 아리야 BOX 연결 설정을 열어 wss://인증서와일치하는호스트:8765/box 와 token을 입력합니다. 기존 Groq 키, 날씨 설정, TTS 설정을 재사용합니다. 태블릿에서 음성 서비스를 실행합니다.
6. HA 사이드바에서 BOX와 Y700 연결을 확인하고 듣기를 켭니다. 말 걸기 버튼으로 인사와 질문 인식을 먼저 시험하고 “아리야”로 확인합니다. 앱 옵션의 mic_gain_db는 기본 +3 dB, 발화 감지 RMS threshold는 450입니다. 조용한 방에서 오작동하면 게인을 낮추거나 문턱값을 올립니다. 변경 후 앱을 재시작합니다.

## 음성과 화면

듣기가 켜지면 16 kHz 모노 PCM을 암호화된 ESPHome API로 읽습니다. HA에서 저역 잡음과 DC 오프셋을 줄이고 게인을 적용한 후 WSS로 Y700에 전달합니다. V2도 현재 왼쪽 채널만 사용합니다. 빔포밍과 AEC는 구현하지 않았습니다. Y700에서 별도 Sherpa 인스턴스가 호출어를 감지합니다. 대기 소리는 집 안에서 처리하며 호출 후 Google 음성인식과 일반 질문용 Groq를 사용합니다. 질문과 답변은 HA에서 한글 비트맵으로 그려 LCD로 전송합니다. 음성 합성에는 Y700의 Supertonic 또는 Google 설정이 사용됩니다.

Android 13 이상에서 Google 인식 서비스의 외부 PCM 입력 지원이 필요합니다. 미지원 서비스는 태블릿 마이크를 열 수 있으므로 반드시 두 기기를 떨어뜨려 입력 위치를 검증합니다. 태블릿과 BOX가 같은 발화를 동시에 감지할 경우 선점 처리는 아직 없습니다. 음악 재생 중에는 자기 소리를 호출어로 인식하지 않도록 자동 감지를 쉽니다. HA 말 걸기 버튼은 사용할 수 있습니다.

## DLNA

신뢰하는 가정 LAN에서만 dlna를 켜고 interface에 HA 네트워크 인터페이스 이름을 지정합니다. HA 호스트의 gmediarender가 Ariya BOX 이름으로 수신합니다. HA의 DLNA Digital Media Renderer 통합에서 추가한 뒤 사용 권한이 있는 로컬 오디오로 확인합니다. GStreamer가 16 kHz 모노로 변환하며 최종 전송은 Wi-Fi입니다. 음악 감상용 고음질 경로는 아닙니다. DLNA는 로컬 네트워크에 노출되며 별도 접속 암호가 없습니다.

Y700의 멜론 앱과 알림 접근, 멜론 설정이 필요합니다. Y700이 곡 검색과 매칭을 맡고 제목, 가수, ID를 반환합니다. 곡 ID는 스트림 URL이 아닙니다. Android가 Ariya BOX 경로를 노출하고 멜론 세션이 원격 출력 상태여야 재생합니다. 경로 전환이 안 되면 멜론에서 직접 선택해야 하며 앱이 해당 기능을 제공하지 않으면 자동 재생을 사용할 수 없습니다. 태블릿 호출은 기존 로컬 출력을 유지하며 BOX에서 복귀할 때 Edifier 경로를 확인합니다. 동시 독립 재생은 지원하지 않습니다.

BOX 원격 재생이 확인된 멜론 세션에서만 기존 Y700 가사 공급자와 타임스탬프를 사용합니다. 앞줄, 현재 줄, 다음 줄을 표시합니다. 동기 가사가 없으면 제목과 가수만 표시합니다. 고정 지연 보정은 250 ms이며 실기 측정이 필요합니다. 다른 DLNA 송신기에서 재생한 곡에는 이 가사 경로가 적용되지 않습니다.

## 검증

ESPHome 2026.12.3으로 V1과 V2를 각각 컴파일했습니다. 검사용 바이너리는 예시 Wi-Fi와 임시 키로 만들었으므로 배포하지 않습니다. Python 3.12, aioesphomeapi 46.34.0, aiohttp 3.14.5, Pillow 13.0.0, fonts-noto-cjk로 다음 테스트를 실행합니다.

```sh
python -m unittest discover -s tests -v
```

실기 전 확인할 항목은 LCD 리셋과 색상, I²C 확장기 주소(기본 0x20, 스캔에서 0x24이면 exp_address 수정), 마이크 채널과 신호 크기, Google 외부 PCM, TTS 지연, DLNA 디코딩과 경로 복귀, 가사 싱크입니다. Android 빌드, HA 앱 설치와 종단 간 재생 검증은 남아 있습니다.

[제조사 회로도 및 자료](https://docs.waveshare.com/ESP32-S3-Touch-LCD-1.85C/Resources-And-Documents) · [ST77916 패널 레지스터 및 핀 참고](https://github.com/patrick3399/esphome_components/blob/main/devices/waveshare/esp32s3-touch-lcd-1.85c.yaml) · [HA DLNA](https://www.home-assistant.io/integrations/dlna_dmr/) · [Google 외부 입력](https://developer.android.com/reference/android/speech/RecognizerIntent#EXTRA_AUDIO_SOURCE)

## 0.2.0 · 표정과 움직임

로봇의 외장, 유리 반사와 배경은 시작 시 PSRAM에 한 번 계산합니다. 표정, 시선, 기울기와 크기는 경과 시간에 맞춰 바뀝니다. 인사 중에는 눈웃음과 윙크, 질문 중에는 고개 기울임, 생각 중에는 위를 보는 표정과 움직이는 점 세 개가 나타납니다. 답변과 인사는 스피커가 받은 PCM을 20 ms 구간으로 분석해 입을 움직이고 음악은 같은 신호로 머리 움직임을 조절합니다. 재생 시점은 버퍼 기록량으로 추정하므로 실제 I²S 지연은 실기에서 조정해야 합니다.

33 ms 간격으로 화면을 갱신하도록 설정하고, 바뀐 세로 영역만 RGB565 행 단위로 보냅니다. 실제 완료된 그리기 호출 수를 약 3초마다 집계하여 HA 앱에 표시합니다. 이는 LCD 패널의 물리적 주사율과 다를 수 있습니다. 실기에서 음성 끊김과 프레임 속도를 함께 점검하세요.

개발용 미리보기는 실제 그리기 함수에 예시 자막과 모의 음량을 넣어 15초간 실행합니다. 저장소 루트에서 아래와 같이 재현할 수 있습니다. C++20, Python, Pillow, fonts-noto-cjk, FFmpeg가 필요합니다.

```sh
g++ -std=c++20 -O3 tests/preview.cpp -o /tmp/ariya-preview
PYTHONPATH=. python tests/preview.py | /tmp/ariya-preview | ffmpeg -f rawvideo -pix_fmt rgb565be -s 360x360 -r 30 -i pipe: -vf 'scale=720:720:flags=lanczos,format=yuv420p' -c:v libx264 -crf 15 -movflags +faststart Ariya-Motion.mp4
```

## 0.2.1 · 통신 복구

운영 중에는 ADB가 필요하지 않습니다. 태블릿이 로컬 앱에 WSS 연결을 열고, 로컬 앱이 ESPHome API에 별도로 연결합니다. 연결 주소는 집 안에서 HA의 내부 주소로 해석되고 인증서 이름이 일치하는 호스트를 권장합니다. 외부 접속용 역방향 프록시나 포트 포워딩은 필요하지 않습니다.

Y700 개발 브랜치는 음성 처리와 연결 확인을 별도 스레드로 수행합니다. 실패가 감지되면 1초부터 최대 15초까지 간격을 늘려 재시도합니다. 단절 감지와 TLS 연결에 걸리는 시간은 별도입니다. HA 측은 지연된 음성 쓰기를 400 ms에 중단하고 이전 연결의 미완료 마이크 응답을 폐기합니다. 진행 중인 대화를 복구하지는 않습니다.

로컬 테스트에는 임시 인증서를 만드는 openssl이 필요합니다. Python 클라이언트로 연결 재수립과 음성 전송을 검증하며 Android Wi-Fi 절전, 앱 강제 종료, 실기 지연 시간은 별도 확인 대상입니다.

## 0.3.0 · Y700 공용 음성 파이프라인 & 아이 학습 도우미

- Y700 `Slideshow` 앱의 호출어·전처리·음성인식·멜론·Groq 코어를 BOX가 직접 공유하는 프로토콜 v2를 추가했습니다(기존 Y700 2.7.86과 하위 호환).
- **이어 말하기 (`wake_seamless`)**: "아리야 apple 무슨 뜻이야?"처럼 바로 질문하면 인사를 생략하고 즉시 `LISTEN`으로 전환해 끊김 없이 인식합니다. "아리야"만 부르면 기존처럼 인사 후 듣습니다.
- **적응형 VAD & Y700 주도 종료**: `Utterance`가 대기 중 주변 소음 바닥을 추적해 작은 아이 목소리에도 반응하며, Y700의 Google STT 종료/로컬 종료(`{"stage":"think"}`)와 무음·취소 복귀(`{"stage":"idle"}`)를 우선 수용합니다.
- **학습 자막 & 볼륨 제어**: LCD 자막 줄바꿈 시 영단어가 중간에 잘리지 않도록 단어 단위 줄바꿈을 적용했고, `{"volume": ...}` 메시지로 BOX 스피커 음량을 음성으로 조절할 수 있습니다.
- 펌웨어 `ariya.h`는 16-bit 샘플 정렬을 유지하고 FIFO 오버플로우 카운터(`dropped`)를 보고합니다.
