#include <cstdio>
#include <iostream>
namespace esphome::display {enum {COLOR_BITNESS_565};}
#include "../firmware/ariya.h"
struct Screen {
 uint16_t p[360][360]{};
 void draw_pixels_at(int x,int y,int w,int,const uint8_t* data,int,bool){
   std::copy_n(reinterpret_cast<const uint16_t*>(data),w,&p[y][x]);
 }
 void output(){
   uint8_t row[720];
   for(int y=0;y<360;y++){
     for(int x=0;x<360;x++){
       int v=ariya::sq(x-180)+ariya::sq(y-180)<32400?p[y][x]:0;
       row[x*2]=v;row[x*2+1]=v>>8;
     }
     fwrite(row,1,sizeof row,stdout);
   }
 }
};
int main(){
 Screen d;
 uint8_t planes[3][2880]{};
 std::cin.read((char*)planes,sizeof planes);
 for(int i=0;i<450;i++){
   int t=i*1000/30;
   int mode=t<1800?0:t<4150?1:t<7000?2:t<8550?3:t<12000?4:t<14200?7:0;
   ariya::caption=t>=5100 && t<12000;
   std::copy_n(planes[t<6100?0:t<8550?1:2],2880,ariya::layer);
   float amp=mode==7?std::pow(.5f+.5f*std::cos((t-12000)*.01256637f),4):
     ((t>2060 && t<3800)||(t>8800 && t<11500))?std::max(0.f,.34f+.42f*sinf(t*.023f)+.21f*sinf(t*.014f)):0;
   ariya::meter.bins[0]={uint32_t(t),amp};ariya::meter.pos=1;
   ariya::draw(d,t,mode);
   d.output();
 }
}
