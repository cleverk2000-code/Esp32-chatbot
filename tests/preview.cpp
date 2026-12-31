#include <cstdio>
#include <iostream>
namespace esphome {
struct Color { unsigned char r,g,b; };
}
#include "../firmware/ariya.h"
using esphome::Color;
struct Screen {
 Color p[360][360];
 void draw_pixel_at(int x,int y,Color c){if(x>=0&&x<360&&y>=0&&y<360)p[y][x]=c;}
 void fill(Color c){for(auto &row:p)for(auto &v:row)v=c;}
 void filled_rectangle(int x,int y,int w,int h,Color c){for(int i=0;i<w;i++)for(int j=0;j<h;j++)draw_pixel_at(x+i,y+j,c);}
 void filled_circle(int x,int y,int r,Color c){for(int i=-r;i<=r;i++)for(int j=-r;j<=r;j++)if(i*i+j*j<=r*r)draw_pixel_at(x+i,y+j,c);}
 void circle(int x,int y,int r,Color c){for(float a=0;a<6.284;a+=.001)draw_pixel_at(round(x+r*cos(a)),round(y+r*sin(a)),c);}
};
int main(){
 Screen d;
 std::cin.read((char*)ariya::layer,2880);
 for(int i:{0,1,2,4}){
   ariya::caption=i==4;
   ariya::draw(d,930,i);
   printf("P6\n360 360\n255\n");
   fwrite(d.p,1,sizeof d.p,stdout);
 }
}
