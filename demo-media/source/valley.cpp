// Valley sunrise. Coordinates in metres, +Y into the scene, +Z up.
// A small perspective triangle renderer with a mirrored pass for the lake.
#include <cmath>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <random>
using namespace std;
const float PI=3.14159265f,T=2*PI;
struct V{
 float x,y,z;
 V operator+(V p) const{return{x+p.x,y+p.y,z+p.z};}
 V operator-(V p) const{return{x-p.x,y-p.y,z-p.z};}
 V operator*(float a) const{return{x*a,y*a,z*a};}
 float dot(V p)const{return x*p.x+y*p.y+z*p.z;}
 V norm()const{return *this*(1/sqrtf(max(dot(*this),1e-10f)));}
 V cross(V p)const{return{y*p.z-z*p.y,z*p.x-x*p.z,x*p.y-y*p.x};}
};
V Z{0,0,1},L=V{-.75,-.40,.65}.norm();
V col(int c){return{float(c>>16),float(c>>8&255),float(c&255)};}
V mix(V a,V b,float t){return a+(b-a)*clamp(t,0.f,1.f);}
float sq(float x){return x*x;}
mt19937 rng(103);
float r(float a=0,float b=1){return a+(b-a)*(rng()/4294967296.f);}
struct P{V p,c;};
struct Tri{P a,b,c;};
vector<Tri> scene;
void tri(P a,P b,P c){scene.push_back({a,b,c});}
void quad(P a,P b,P c,P d){tri(a,b,c);tri(c,d,a);}
V lit(V c,V n,float ao=1){
 float s=n.dot(L),l=.72f+.13f*n.z+.50f*max(0.f,s);
 return (c*l+V{34,8,-18}*s+V{5,13,18})*ao;
}
void ball(V p,V rr,int c,int N=12,float ao=1){
 auto pt=[&](float a,float b)->P{
  V q{cosf(a)*cosf(b),sinf(a)*cosf(b),sinf(b)};
  return {p+V{rr.x*q.x,rr.y*q.y,rr.z*q.z},lit(col(c),V{q.x/rr.x,q.y/rr.y,q.z/rr.z}.norm(),ao*(.92+.08*q.z))};
 };
 int M=N/2;
 for(int i=0;i<N;i++){
  float a=i*T/N,u=(i+1)*T/N; P f=pt(a,-PI/2),g=pt(u,-PI/2);
  for(int j=1;j<=M;j++){
    float v=j*PI/M-PI/2;P h=pt(u,v),k=pt(a,v);quad(f,g,h,k);f=k;g=h;
  }
 }
}
void rod(V a,V b,float R,float Q,int c,int N=8){
 V d=(b-a).norm(),u=d.cross(V{.1,1,.01}).norm(),v=d.cross(u);
 auto f=[&](float t){return u*cosf(t)+v*sinf(t);};
 V prev=f(0);
 for(int i=1;i<=N;i++){
  V next=f(i*T/N),k=lit(col(c),((prev+next)*.5f+d*((R-Q)/sqrtf((b-a).dot(b-a)))).norm());
  quad({a+prev*R,k},{a+next*R,k},{b+next*Q,k},{b+prev*Q,k}); prev=next;
 }
}
void pine(V p,float h,int c){
 rod(p,p+Z*(h*.45f),.055*h,.045*h,0x733f2c,6);
 for(int j=0;j<3;j++){
 float z=.16f+.19f*j; rod(p+Z*(z*h),p+Z*((.59f+j*.205f)*h),(.22f-.035f*j)*h,0,c,10);
 }
}
void island(float x,float y,float w,float d,float h,int c,int count){
 V base{x,y,-.24};ball(base,{w+.33f,d+.33f,h*.63f},0xc19567,44);
 ball(base,{w,d,h},c,48);
 for(int i=0;i<count;i++){
 float a=r(0,T),b=r(.05,.965); V p=base+V{w*cosf(a)*b,d*sinf(a)*b,h*sqrtf(1-b*b)};
 float z=r(.6,2.6);
 if(i%5==0)ball(p,{z*.34f,z*.28f,z*.29f},i%3?0x90b25b:0xfba343,12);
 else pine(p-Z*.1f,z,(int[]){0x21675d,0x357f66,0x2a7266,0x43966d,0x23635d}[i%5]);
 }
}
V ring(float a){return{cosf(a),sinf(a),0};}
void balloon(V o,float s,int ca,int cb,int cc,float turn){
 auto at=[&](float a,float b){
 float R=2.24*cosf(b)*(1+.19f*sinf(b))*(.965f-.035f*cosf(a*16));
 return o+(ring(a+turn)*R+Z*(2.54*sinf(b)))*s;
 };
 for(int i=0;i<16;i++){
 float A=T*i/16;
 for(int j=0;j<10;j++)for(int k=0;k<45;k++){
 float a=A+T*j/160,b=-1.33f+2.9f*k/45,u=a+T/160,v=b+2.9f/45;
 int c=(i%2?cb:(i%4?ca:cc));
 if(k<2||k==8||k==41)c=0xf4aa44;
 if(k==3||k==4)c=0x196565;
 auto point=[&](float a,float b)->P{
 V p=at(a,b),n=(at(a+.0007f,b)-p).cross(at(a,b+.0007f)-p).norm();
 V l=lit(col(c),n,.98-.042*cosf(16*a));
 l=l+V{28,10,2}*max(0.f,-n.x);
 return{p,l};
 };
 quad(point(a,b),point(u,b),point(u,v),point(a,v));
 }
 if(s>.65){
  V q=at(A,-1.29);
  for(int j=1;j<=18;j++){
   V p=at(A,-1.29f+2.8f*j/18);
   rod(q,p,.013*s,.013*s,0xffca7c,5);q=p;
  }
 }
 if(i%2==0){
 V q=at(A,-.18)+ring(A+turn)*(.125f*s);
 for(int j=1;j<=18;j++){
  float f=j/18.f,a=A+f*T/8;
  V p=at(a,-.18f-.22f*sinf(f*PI))+ring(a+turn)*(.125f*s);
  rod(q,p,.015*s,.015*s,0xffdb90,5);q=p;
 }
 ball(q,V{.065,.065,.085}*s,0xe79334,8);
 }
 if(i%4==0)rod(at(A,-1.30),o+(ring(A+turn)*.36f-Z*3.22f)*s,.025*s,.025*s,0x6b3e2b);
 }
 auto z=[&](float b){return o+Z*(b*s);};
 rod(z(-2.51),z(-2.39),.48*s,.53*s,0x954025,24);
 rod(z(-2.68),z(-2.51),.095*s,.11*s,0x753c2d);
 ball(z(-2.55),V{.12,.12,.21}*s,0xffc056,12);
 rod(z(-3.79),z(-3.18),.32*s,.41*s,0xb36125,20);
 rod(z(-3.27),z(-3.15),.428*s,.428*s,0x733827,20);
 rod(z(-3.76),z(-3.69),.35*s,.35*s,0x7b3c25,20);
 for(int j=0;j<10;j++){
 V d=ring(turn+T*j/10)*s;
 rod(z(-3.71)+d*.33f,z(-3.26)+d*.39f,.017*s,.017*s,0xf6ba56,5);
 if(j%2)ball(z(-3.41)+d*.40f,V{.075,.075,.12}*s,0xffdd93,8);
 }
}
void mountain(float x,float y,float w,float h,int c,int snow){
 V tip{x,y,h};V old[3];
 for(int i=0;i<=20;i++){
 float a=T*i/20;
 V u=ring(a),v=u*(w*(.9f+.11f*cosf(7*a))),b=tip+v-Z*(h+.5f);
 V q=tip+(b-tip)*(.20f+.08f*cosf(9*a)),m=tip+(b-tip)*(.55f+.06f*sinf(5*a))+u*(.05f*w);
 if(i){
 V n=(q-old[0]).cross(tip-q).norm(),l=lit(col(c),n),l2=lit(col(c),(b-old[2]).cross(m-b).norm());
 V t=snow?lit(col(0xfff3da),n):l;
 tri({tip,t},{q,t},{old[0],t});
 quad({q,l},{old[0],l},{old[1],l2},{m,l2});
 quad({old[1],l2},{m,l2},{b,l2},{old[2],l2});
 }
 old[0]=q;old[1]=m;old[2]=b;
 }
}
void landscape(){
 for(int i=-5;i<=5;i++)mountain(i*11,74+r(-6,5),r(12,21),r(7,16),0x599dab,1);
 for(int i=-4;i<=4;i++)mountain(i*11+4,48+r(-4,4),r(9,17),r(4,10),0x4b9b91,0);
 for(int i=-3;i<=3;i++)island(i*10,38+r(-5,3),r(7,13),7,r(1.4,5),0x5ea77d,31);
 island(-17,19,14,6,3,0x86b55a,64);island(18,14,12,5,2.7,0x87b84b,54);
 island(5,8,3.6,2,1.1,0xaac95d,14);island(-11,2,6,3,1.7,0x91b946,26);
 island(-8,-7,5,4,2,0x83a833,23);island(8,-10,5,5,2.8,0xa6be4a,16);
 for(int side=0;side<2;side++)for(int i=0;i<115;i++){
 float a=r(0,T),b=r(.44,.95);
 float x=side?8:-8,y=side?-10:-7,h=side?2.8:2;
 V p=V{x,y,-.24}+V{5*cosf(a)*b,(side?5:4)*sinf(a)*b,h*sqrtf(1-b*b)};
 float z=r(.13,.52); V q=p+V{r(-.12,.12),0,z};
 rod(p-Z*.15f,q,.018,.012,0x567728,5);
 ball(q,{.076,.076,.060},(int[]){0xffe9b6,0xffad08,0xff7743}[i%3],8);
 }
 const V centers[]={{-22,35,12},{-9,43,14.7},{8,42,11.9},{23,35,12.8},{0,50,15.7}};
 for(int i=0;i<5;i++){
 V p=centers[i];
 float s=(float[]){2.25,1.5,1.35,2.8,1.13}[i];
 for(int j=-3;j<=3;j++){
 float a=s*(1-.24f*abs(j))*r(.67f,1.1f);
 ball(p+V{.69f*j*s,r(-.3,.3),a*.63f},{a*1.4f,a,a*1.02f},0xfff6da,20);
 }
 }
}
const int W=2560,H=1440;
struct Pix{V c;float d;};
Pix img[H][W];unsigned char out[H][W][3];
float cx,yaw;
const int S=3072;
static float shadow[S][S];
const V U=V{L.y,-L.x,0}.norm(),D=L.cross(U);
V sh(V p){return{p.dot(U)*47+S/2,p.dot(D)*47+S/2,p.dot(L)};}
void shadowMap(){
 for(auto& line:shadow)fill(line,line+S,-100.f);
 for(auto& tr:scene){
 V p=sh(tr.a.p),b=sh(tr.b.p),c=sh(tr.c.p),u=b-p,v=c-p;
 int x0=max(0,int(min({p.x,b.x,c.x}))),x1=min(S-1,int(max({p.x,b.x,c.x})));
 int y0=max(0,int(min({p.y,b.y,c.y}))),y1=min(S-1,int(max({p.y,b.y,c.y})));
 if(x0>x1||y0>y1)continue;
 float det=u.x*v.y-u.y*v.x;if(fabsf(det)<1.e-5)continue;
 for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
 float h=((x-p.x)*v.y-(y-p.y)*v.x)/det,j=((y-p.y)*u.x-(x-p.x)*u.y)/det;
 if(h<0||j<0||h+j>1)continue;
 float z=p.z+u.z*h+v.z*j;
 shadow[y][x]=max(shadow[y][x],z);
 }
 }
}
float shade(V p){
 V q=sh(p);int x=roundf(q.x),y=roundf(q.y);
 if(x<2||x>S-3||y<2||y>S-3)return 0;
 float f=0;
 for(int j=y-1;j<=y+1;j++)for(int i=x-1;i<=x+1;i++)f+=float(shadow[j][i]>q.z+.11f);
 return f/9.f;
}
P project(P p,bool mirror){
 V q=p.p-V{cx,-22,8};if(mirror)q.z=-p.p.z-8;
 float x=q.x*cosf(yaw)-q.y*sinf(yaw),y=q.x*sinf(yaw)+q.y*cosf(yaw);
 float z=.99027f*y-.13917f*q.z;
 float k=W/z;
 float f=1-expf(-.012f*max(0.f,y-23));
 return{{W*.5f+x*k,H*.5f-(.13917f*y+.99027f*q.z)*k,1/z},mix(p.c,V{255,228,200},f)};
}
void draw(Tri tr,bool m,bool cast=false){
 P a=project(tr.a,m),b=project(tr.b,m),c=project(tr.c,m);
 V p=a.p,u=b.p-p,v=c.p-p;
 int x0=max(0,int(min({p.x,b.p.x,c.p.x}))),x1=min(W-1,int(max({p.x,b.p.x,c.p.x})));
 int y0=max(0,int(min({p.y,b.p.y,c.p.y}))),y1=min(H-1,int(max({p.y,b.p.y,c.p.y})));
 if(x0>x1||y0>y1)return;
 float det=u.x*v.y-u.y*v.x;if(fabsf(det)<1.e-5)return;
 for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){
 float h=((x-p.x)*v.y-(y-p.y)*v.x)/det,j=((y-p.y)*u.x-(x-p.x)*u.y)/det;
 if(h<0||j<0||h+j>1)continue;
 float z=p.z+u.z*h+v.z*j;
 if(z>img[y][x].d){
  V color=a.c+(b.c-a.c)*h+(c.c-a.c)*j;
  if(cast&&z>.018f&&tr.a.p.z<8.f){
   V world=(tr.a.p*(p.z*(1-h-j))+tr.b.p*(b.p.z*h)+tr.c.p*(c.p.z*j))*(1.f/z);
   float f=shade(world);
   color=mix(color,color*.56f+V{4,19,31},f);
  }
  img[y][x]={color,z};
 }
 }
}
V sky(float x,float y){
 float s=y/H;
 float l=expf(-7.f*(sq(x/W-.17)+sq(s-.24)));
 return mix(V{69,171,199},V{255,232,180},s*2.65f)+V{98,40,18}*l;
}
void frame(float t,size_t n){
 cx=-1.2f+t*2.4f;yaw=-cx*.041f;
 static V lake[H][W];
 for(auto &row:img)for(auto& px:row)px.d=0;
 for(auto &a:scene)draw(a,true);
 for(int y=0;y<H;y++){
  int dy=clamp(y+int(7*sinf(.57f*y+7*t)+5*sinf(.17f*y+3*t)),0,H-1);
  for(int x=0;x<W;x++){
  auto p=img[dy][clamp(x+int(5*sinf(y*2+t*5)),0,W-1)];
  V c=p.d>0?p.c:sky(x,0);
  float g=sq(sinf(.015f*x+2*t)+sinf(y*.6f+.003f*x+9*t)+sinf(y*.19f-.007f*x+3*t));
  lake[y][x]=mix(mix(V{171,222,200},V{47,176,175},y*1.f/H),c,.36f)+V{9,8,6}*(g*.4f)+V{170,141,87}*max(0.f,g-8.f);
  }
 }
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
 float d=((y-H*.5f)/W*.99027f+.13917f)/8;
 img[y][x]=d>.0066f?Pix{lake[y][x],d}:Pix{sky(x,y),0};
 }
 for(size_t i=0;i<scene.size();i++)draw(scene[i],false,i<n);
 for(int y=0;y<H;y++)for(int x=0;x<W;x++){
 V c=img[y][x].c;
 out[y][x][0]=clamp(c.z,0.f,255.f);out[y][x][1]=clamp(c.y,0.f,255.f);out[y][x][2]=clamp(c.x,0.f,255.f);
 }
 fwrite(out,1,sizeof out,stdout);
}
int main(int argc,char** argv){
 landscape();shadowMap();auto n=scene.size();
 for(int i=0;i<(argc>1?atoi(argv[1]):120);i++){
 float t=i/119.f;scene.resize(n);
 balloon({-2.1f+.5f*t,1,4.98f+.47f*sinf(4*t-.8f)},1,0xf06432,0xffedba,0xd94225,.55f*t);
 balloon({6.7f+.8f*t,13,5.3f+.6f*sinf(4*t)},.61f,0x179e8c,0xffe9af,0x286366,-.5f*t);
 balloon({-10.2f-.5f*t,16,5.8f+.4f*cosf(4*t)},.38f,0xf89a27,0xfff1ce,0xe95832,.4f*t);
 frame(t,n);
 }
}
