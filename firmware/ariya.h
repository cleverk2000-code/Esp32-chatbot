#pragma once
#include <algorithm>
#include <cmath>
#include <mutex>
#include <string>
#include <vector>
#include <cstdint>

namespace ariya {
// 240 x 96 monochrome caption layer. The host rasterizes Korean and English.
inline uint8_t layer[2880];
inline bool caption = false;
inline int phase = 5;
inline bool tap = false;
inline uint32_t last = 0;
inline std::mutex lock;
inline uint8_t fifo[16384];
inline size_t head = 0, count = 0;
inline void capture(const std::vector<uint8_t>& x) {
  std::lock_guard<std::mutex> g(lock);
  for (auto b : x) {
    fifo[head++ % sizeof fifo] = b;
    if (count < sizeof fifo) ++count;
  }
}
inline void clear() {
  std::lock_guard<std::mutex> g(lock);
  count = 0;
  tap = false;
}
inline std::string read_pcm() {
  std::lock_guard<std::mutex> g(lock);
  size_t n = std::min(count / 640, size_t(6)) * 640;
  std::string s(2*n,'0');
  for (size_t i=0; i<n; ++i) {
    auto b = fifo[(head-count--) % sizeof fifo];
    s[i*2] = "0123456789abcdef"[b>>4];
    s[i*2+1] = "0123456789abcdef"[b&15];
  }
  return s;
}
inline int digit(char c) {
  return c>='0' && c<='9' ? c-'0' : c>='a' && c<='f' ? c-'a'+10 : -1;
}
template<class Json, class Speaker>
void exchange(Json root, Speaker* speaker, int stage, const std::string& pcm, bool enabled, uint32_t now, const std::string& pixels) {
  last = now;
  if (pixels=="-") caption=false;
  if (pixels.size()==sizeof(layer)*2) {
    caption=true;
    for(size_t i=0;i<sizeof(layer);++i){
      int a=digit(pixels[2*i]), b=digit(pixels[2*i+1]);
      if(a<0 || b<0){caption=false;break;}
      layer[i]=16*a+b;
    }
  }
  phase = (stage>=0 && stage<=7) ? stage : 5;
  root["enabled"] = enabled;
  root["tap"] = enabled && tap;
  tap = false;
  if (!enabled && phase!=7) { clear(); return; }
  if (phase==0 || phase==2) root["audio"] = read_pcm();
  else clear();
  if ((phase==1 || phase==4 || phase==7) && !pcm.empty() && pcm.size()<=7680 && pcm.size()%4==0) {
    std::vector<uint8_t> bytes(pcm.size()/2);
    for (size_t i=0;i<bytes.size();++i) {
      int a=digit(pcm[2*i]), b=digit(pcm[2*i+1]);
      if (a<0 || b<0) return;
      bytes[i]=16*a+b;
    }
    root["accepted"] = speaker->play(bytes.data(),bytes.size());
  }
}
template<class Display>
void draw(Display& d,uint32_t t,int mode) {
  using esphome::Color;
  Color bg(10,17,42), ink(15,27,61), coral(255,126,147), milk(255,248,220);
  Color palette[]={{98,223,210},{255,201,93},{96,232,240},{180,158,255},
                   {255,176,118},{245,123,129},{107,136,168},{164,242,134}};
  auto accent=palette[mode];
  d.fill(bg);
  auto dot=[&](int x,int y,int r,Color c){ d.filled_circle(x,y,r,c); };
  int bob=int(4*sin(t*.004)), gaze=mode==3?10:int(4*sin(t*.002));
  if(caption && mode!=5 && (mode!=6 || phase==7)) {
    for(int sign:{-1,1}){
      int x=180+sign*43,y=87+bob;
      if(t%4200<150) d.filled_rectangle(x-16,y,32,6,accent);
      else {
        dot(x,y,23,milk); dot(x+gaze,y,19,accent); dot(x+gaze,y,14,ink);
        dot(x+gaze-5,y-6,5,milk);
      }
      dot(x+sign*28,116,7,coral);
    }
    if(mode==4) dot(180,126,9+int(5*sin(t*.026)),coral);
    else for(int i=-13;i<=13;i++) dot(180+i,130-i*i/28,3,milk);
    for(int j=0;j<96;j++) for(int i=0;i<240;i++){
      if(layer[30*j+i/8] & (128>>(i%8)))
        d.draw_pixel_at(60+i,155+j,(j>=32 && j<64)?milk:accent);
    }
    for(int i=-3;i<=3;i++){
      int h=10+int(7*sin(t*.014+i*1.5));
      d.filled_rectangle(177+12*i,281-h,6,2*h,accent);
    }
    return;
  }
  for(int j=0;j<3;j++) d.circle(180,180,169+j,accent);
  for(int i=-1;i<=1;i++){
    int h=mode==3?int(8*sin(t*.01+i*2)):0;
    dot(180+i*25,62+abs(i)*6+h,i?5:8,accent);
  }
  for(int sign:{-1,1}) {
    int x=180+sign*66,y=151+bob;
    for(int i=-10;i<=10;i++) dot(x+sign*20+i,213+bob,8,coral);
    if(mode==6 || t%4170<140 || mode==1) {
      for(int i=-25;i<=25;i++) dot(x+i,y+(mode==1?1:-1)*(i*i/48-5),5,accent);
    } else {
      int r=mode==2?40:34;
      dot(x,y,r,milk);
      dot(x+gaze,y+(mode==3?-7:3),r-7,accent);
      dot(x+gaze,y+(mode==3?-7:3),r-12,ink);
      dot(x+gaze-8,y-9,8,milk); dot(x+gaze+9,y+6,4,milk);
      if(mode==5) for(int i=-18;i<=18;i++) dot(x+i,y-47+sign*i/3,4,accent);
    }
  }
  if(mode==1 || mode==4) {
    int r=15+int(9*sin(t*.022));
    dot(180,222+bob,r,milk); dot(180,225+bob,r-5,coral);
  } else if(mode==3 || mode==6) dot(180,220+bob,8,accent);
  else for(int i=-24;i<=24;i++) dot(180+i,230+bob+(mode==5?1:-1)*i*i/40,4,milk);
  for(int i=-4;i<=4;i++){
    int h=(mode==2 || mode==4 || mode==7)?10+int(9*sin(t*.014+i*1.8)):2;
    d.filled_rectangle(177+12*i,282-h,6,2*h+1,accent);
  }
}
}
