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
inline unsigned frames=0, fps10=0;
inline uint32_t window_start=0;
// Keep 20 ms envelopes on the estimated I2S playback clock, not packet arrival.
struct Meter {
  uint32_t end=0;
  struct Point { uint32_t start; float value; } bins[48]{};
  unsigned pos=0;
  void add(const uint8_t *pcm,size_t n,uint32_t now) {
    if(!n)return;
    if(!pos || int32_t(now-end)>0 || int32_t(end-now)>720) end=now+28;
    for(size_t off=0;off+1<n;off+=640) {
      size_t stop=std::min(off+640,n);
      int sum=0;
      for(size_t i=off;i+1<stop;i+=2)sum+=std::abs(int(int16_t(pcm[i]|(pcm[i+1]<<8))));
      bins[pos++%48]={end,std::min(1.f,sum/(1800.f*(stop-off)))};
      end+=(stop-off+16)/32;
    }
  }
  float at(uint32_t t) const {
    for(unsigned i=0;i<std::min(pos,48u);i++) {
      auto b=bins[(pos-1-i)%48];
      int age=int32_t(t-b.start);
      if(age>=0)return age<48?b.value:0.f;
    }
    return 0;
  }
};
inline Meter meter;
inline bool tap = false;
inline uint32_t last = 0;
inline std::mutex lock;
inline uint8_t fifo[16384];
inline size_t head = 0, count = 0;
inline uint32_t dropped = 0;
inline void capture(const std::vector<uint8_t>& x) {
  std::lock_guard<std::mutex> g(lock);
  size_t len = x.size() & ~size_t(1);
  for (size_t i = 0; i < len; ++i) {
    fifo[head++ % sizeof fifo] = x[i];
    if (count < sizeof fifo) ++count;
    else ++dropped;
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
  root["fps10"]=fps10;
  root["dropped"] = dropped;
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
    size_t sent=speaker->play(bytes.data(),bytes.size());
    meter.add(bytes.data(),sent,now);
    root["accepted"]=sent;
  }
}

// RGB565 in panel byte order. All surface lighting is baked once in PSRAM.
using Pixel=uint16_t;
inline Pixel rgb(int r,int g,int b) {
  return __builtin_bswap16(((r&248)<<8)|((g&252)<<3)|(b>>3));
}
inline float sat(float x){return std::clamp(x,0.f,1.f);}
inline float ease(float x){x=sat(x);return x*x*(3-2*x);}
inline int sq(int a){return a*a;}
inline Pixel blend(Pixel a,Pixel b,int k){
  if(k<=0)return a;
  if(k>=32)return b;
  uint32_t i=__builtin_bswap16(a),j=__builtin_bswap16(b);
  i=(i|(i<<16))&0x07e0f81f;
  j=(j|(j<<16))&0x07e0f81f;
  i=(i+(((j-i)*uint32_t(k))>>5))&0x07e0f81f;
  return __builtin_bswap16(i|(i>>16));
}
inline Pixel mix(Pixel a,Pixel b,float k){return blend(a,b,int(32*sat(k)+.5f));}
inline Pixel shell(int x,int y) {
  float u=std::abs(x),v=y;
  Pixel out=0;
  // Metallic ear cups, pearl ceramic surround and a recessed smoked visor.
  float a=(u-121)/25,b=(v-3)/48;
  float e=a*a*a*a+b*b*b*b;
  if(e<1){
    float l=sat(.54f-.34f*b-.15f*a+.27f*cosf(a*6));
    out=mix(rgb(36,57,94),rgb(218,239,255),l);
    if(u>140)out=mix(out,rgb(29,53,93),.45f);
    if(u>=132&&u<=136&&std::abs(v)<26)out=rgb(114,247,255);
    if(u<=127)out=mix(out,rgb(15,28,60),sat((128-u)/9));
  }
  float X=x/124.f,Y=y/105.f;
  float q=X*X*(.32f+.68f*X*X)+Y*Y*(.32f+.68f*Y*Y);
  if(q<1){
    float edge=sqrtf(1-q);
    float l=sat(.20f+.81f*edge-.24f*Y-.12f*X);
    out=mix(rgb(75,106,151),rgb(252,254,255),l);
    out=mix(out,rgb(126,237,255),sat((.21f-edge)*4)*sat(Y+.25f));
    if(y<-81 && sq(x)+sq(y+90)<21)out=rgb(27,65,90);
    if(y<-81 && sq(x)+sq(y+90)<10)out=rgb(43,222,239);
    if(y>81 && y<92 && u<15 && ((int(u)+1)%5<2))out=rgb(106,138,171);
    float f=x/108.f,g=(y-1)/79.f;
    float w=f*f*(.30f+.70f*f*f)+g*g*(.34f+.66f*g*g);
    out=mix(out,rgb(59,80,119),sat((1.17f-w)*6)*.7f);
    if(w<1.03f){
      out=mix(rgb(5,11,32),rgb(22,57,93),sat(.29f-.62f*g-.21f*f));
      if(w>.94f)out=mix(out,rgb(0,4,17),sat((w-.94f)*14));
      // Broad curved studio reflection and narrow rim highlights.
      float h=sat((-g-.46f-f*.24f+f*f*.12f)*14)*sat((1-w)*9);
      out=mix(out,rgb(163,220,255),h*(.04f+.16f*sat(-f-g*.45f)));
      if(w>.80f&&w<.96f)
        out=mix(out,rgb(184,238,255),sat(1-std::abs(w-.89f)*16)*sat(-g-.55f*f-.52f)*.74f);
      if(g>.6f)out=mix(out,rgb(21,121,159),sat((w-.62f)*3)*sat(.97f-w)*2);
    }
  }
  return out;
}
struct Robot {
  static constexpr int W=296,H=214;
  Pixel blank[W*H],face[W*H],sky[360*360],line[360];
  float small=0,tilt=0,smile=0,wide=0,voice=0,sleep=0,look=0,lost=0,dance=0;
  uint32_t prev=0,entered=0;
  int state=-1,top=0,bottom=360;
  Robot(){
    for(int y=0;y<H;y++) for(int x=0;x<W;x++)blank[y*W+x]=shell(x-W/2,y-H/2);
    for(int y=0;y<360;y++)for(int x=0;x<360;x++){
      int d=sq(x-180)+sq(y-180);
      float glow=sat(1-(sq(x-180)+sq(y-155))/39000.f);
      float light=glow*glow;
      int dither=((x*17+y*31+x*y*13)&7);
      auto p=rgb(3+int(18*light)+dither,8+int(92*light)+dither/2,25+int(106*light)+dither);
      if(d>27889)p=mix(p,rgb(42,186,200),sat(1-std::abs(d-29584)/510.f)*.38f);
      sky[y*360+x]=p;
    }
  }
  // Feathered additive-looking neon strokes in local head coordinates.
  void spot(int x,int y,int rx,int ry,Pixel ink,int alpha=32){
    rx=std::max(rx,1);ry=std::max(ry,1);
    for(int j=-ry;j<=ry;j++) {
      int yy=H/2+y+j;
      if(unsigned(yy)>=H)continue;
      int r=int(sqrtf(float(ry*ry-j*j))*rx/ry+.5f);
      int start=std::max(0,W/2+x-r),end=std::min(W-1,W/2+x+r);
      for(int i=start;i<=end;i++){
        auto &p=face[yy*W+i];p=blend(p,ink,alpha);
      }
    }
  }
  void arc(int cx,int cy,int width,int bend,int thick,Pixel ink){
    for(int pass=0;pass<2;pass++)
      for(int x=-width;x<=width;x++) {
        int y=cy+(bend*x*x)/(width*width);
        int r=thick+(pass?0:5);
        spot(cx+x,y,r,r,ink,pass?32:1);
      }
  }
  void features(int mode,float t,float age,float blink){
    std::copy_n(blank,W*H,face);
    Pixel neon=mix(rgb(61,246,255),rgb(255,170,96),lost);
    int gaze=int(look*15+(1-look)*5*sinf(t*1.25f));
    int up=int(-look*15-4*wide);
    // Brief one-sided wink as the greeting ends; two relaxed arcs in music mode.
    for(int k:{-1,1}){
      float wink=(k==1 && mode==1)?1-ease(std::abs(age-1.87f)/.21f):0;
      float lid=std::max(smile,wink);
      int x=k*48+gaze,y=-9+up;
      int h=std::max(2,int((20+wide*5)*(1-blink)*(1-lid)*(1-sleep)));
      int r=int(13+4*lid+wide*2);
      for(int j=5;j>=1;j--)spot(x,y,r+j*4,h+j*3,neon,2);
      if(h<=4)arc(x,y-int(5*lid),17,int(10*lid-4*sleep),3,neon);
      else{
        spot(x,y,r,h,neon);
        spot(x-2,y-h/4,r-3,std::max(1,h*2/3),rgb(154,255,255),22);
        if(h>10)spot(x-5,y-h/2,3,4,rgb(244,255,255));
      }
      if(lost>.25f || (look>.25f && k==1))
        arc(x,y-30,11,3,2,mix(rgb(13,46,70),neon,std::max(look,lost)));
      for(int j=4;j>=0;j--)spot(k*68,21,10+j*2,3+j*2,rgb(255,109,160),j?3:14);
      if(smile>.52f || dance>.5f)
        for(int j=-1;j<=1;j++) spot(k*67+j*6,21,1,3,rgb(255,177,197));
    }
    int open=int(voice*17),my=29+up/3;
    if(open>2){
      spot(gaze/2,my,15,open+3,neon);
      spot(gaze/2,my-1,12,open,rgb(5,29,52));
      if(open>6)spot(gaze/2,my+open/2,8,open/3,rgb(255,137,181));
    }else if(look>.7f)spot(-6,22,6,5,neon);
    else arc(gaze/2,my,int(19-9*sleep-8*look),int(-10+10*sleep+18*lost-4*smile),3,neon);
  }
  template<class Display>void render(Display& d,uint32_t ms,int mode){
    ++frames;
    if(auto elapsed=ms-window_start;elapsed>=3000){
      fps10=frames*10000u/elapsed;
      frames=0;
      window_start=ms;
    }
    float dt=state<0?.033f:std::min(.12f,(ms-prev)*.001f);
    prev=ms;
    if(state!=mode){state=mode;entered=ms;}
    float age=(ms-entered)*.001f,t=(ms%3600000)*.001f;
    auto follow=[&](float &v,float target,float rate){v+=(target-v)*(1-expf(-dt*rate));};
    bool words=caption && mode!=5 && mode!=6;
    follow(small,words?1:0,9);
    follow(sleep,mode==6,9);follow(lost,mode==5,8);
    follow(wide,mode==2,11);follow(look,mode==3,8);follow(dance,mode==7,7);
    float beat=meter.at(ms);
    follow(voice,(mode==4||mode==1)?sat(beat*1.6f):0,beat>voice?30:15);
    follow(smile,mode==1?sat((1.5f-age)*3):dance*sat(sinf(t*3)*2),14);
    float greet=mode==1?sinf(age*9)*expf(-age*2.7f):0;
    follow(tilt,.022f*sinf(t*1.8f)+wide*.117f-look*.17f+greet*.22f+dance*.15f*sinf(t*5.7f),10);
    float blink=1-ease(std::abs(fmodf(t+.85f,3.73f)-2.2f)/.126f);
    features(mode,t,age,blink);
    float scale=.992f-.416f*small+.012f*sinf(t*2.2f)+.087f*greet+.032f*dance*beat;
    int cx=180+int(3*sinf(t*1.5f)+5*look);
    int cy=171-int(72*small+4*sinf(t*2.1f)+15*greet+10*dance*beat)+int(sleep*8);
    int a=int(65536*cosf(tilt)/scale),b=int(65536*sinf(tilt)/scale);
    int span=int(scale*(H/2+std::abs(tilt)*W/2))+3;
    int low=std::max(0,cy-span),high=std::min(360,cy+span);
    if(small>.005f||words||mode==3) high=std::max(high,306);
    for(int y=std::min(top,low);y<std::max(bottom,high);y++){
      std::copy_n(sky+y*360,360,line);
      int u=(W<<15)-cx*a+(y-cy)*b, v=(H<<15)+cx*b+(y-cy)*a;
      for(int x=0;x<360;x++,u+=a,v-=b) {
        if(unsigned(u)<(W<<16)&&unsigned(v)<(H<<16)){
          auto p=face[(v>>16)*W+(u>>16)];
          if(p)line[x]=p;
        }
      }
      if(words && small>.78f && y>=183 && y<279){
        int j=y-183;
        Pixel text=j>=32&&j<64?rgb(245,254,255):rgb(106,220,237);
        for(int i=0;i<240;i++)if(layer[j*30+i/8]&(128>>(i%8)))
          line[60+i]=mix(line[60+i],text,ease((small-.78f)/.21f));
      }
      if(mode==3 && y>=284 && y<=305)for(int k=-1;k<=1;k++){
        int dy=y-295+int(5*sinf(t*6-k*1.4f));
        for(int dx=-4;dx<=4;dx++)if(sq(dx)+sq(dy)<=15)line[180+k*18+dx]=rgb(125,237,255);
      }
      d.draw_pixels_at(0,y,360,1,reinterpret_cast<const uint8_t*>(line),esphome::display::COLOR_BITNESS_565,true);
    }
    top=low;bottom=high;
  }
};
template<class Display> void draw(Display& d,uint32_t t,int mode) {
#ifdef ESP_PLATFORM
  static Robot *bot=[]()->Robot*{
    void *p=heap_caps_malloc(sizeof(Robot),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    return p?new(p) Robot():nullptr;
  }();
#else
  static Robot *bot=new Robot();
#endif
  if(bot)bot->render(d,t,mode);
}
}
