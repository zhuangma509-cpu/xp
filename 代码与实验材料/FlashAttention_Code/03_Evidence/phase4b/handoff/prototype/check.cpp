#include "Vbench.h"
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <random>
#include <algorithm>
#include <cstdint>
#include <fstream>
using namespace std;
Vbench t;
mt19937 rng(39821);
int64_t scaled(int x) {
 int u=x&127,e=u/8;
 return (x>=128?-1:1)*(e? (8+u%8)*(1<<(e-1)):u);
}
int enc[65536];
int n=0, due[4]={}, ec=-1, cnt=0, outputs=0, invalids=0, enc_checks=0;
int64_t acc=0, gold[4]; bool bad=false, flag[4];
void step(int a,int b,bool v=true,bool rst=true,int x=-1){
 ++n; if(x<0)x=rng()&65535;
 t.a=a;t.b=b;t.x=x;t.v=v;t.rst_n=rst;t.clk=0;t.eval();t.clk=1;t.eval();
 if(!rst){cnt=0;acc=0;bad=false;ec=-1;fill(due,due+4,0);}
 if(t.cv!=(ec>=0)||(ec>=0 && t.code!=ec)){printf("encoder fail %d %d %d\n",n,t.code,ec);exit(1);}
 enc_checks+=ec>=0; ec=(rst&&v)?enc[x]:-1;
 int j=n%4;bool want=due[j]==n;
 uint64_t y=gold[j]&((1ULL<<42)-1);
 if(t.ov!=(want?7:0)||t.err!=(want&&flag[j]?7:0)||(want&&(t.s0!=y||t.s1!=y||t.s2!=y))){
  printf("dot fail %d %d %d %lld %lld %lld %lld\n",n,t.ov,t.err,(long long)y,(long long)t.s0,(long long)t.s1,(long long)t.s2);exit(1);}
 outputs+=want;invalids+=want&&flag[j];
 if(rst&&v){
  bad|=(a&127)==127||(b&127)==127;acc+=scaled(a)*scaled(b);
  if(++cnt==32){j=(n+3)%4;due[j]=n+3;gold[j]=bad?0:acc;flag[j]=bad;cnt=0;bad=false;acc=0;}
 }
}
void flush(){for(int k=0;k<5;k++)step(127,127,false);}
int main(){
 for(int x=0;x<65536;x++){
  int best=0;for(int i=1;i<=126;i++){
   int d=abs(2*x-scaled(i)), old=abs(2*x-scaled(best));
   if(d<old||(d==old&&i%2==0))best=i;
  }enc[x]=best;
 }
 step(0,0,false,false);
 for(int x=0;x<65536;x++)for(int j=0;j<32;j++)step(j==0?x>>8:0,j==0?x&255:0,true,true,x);
 flush();printf("isolated pairs %d invalid %d\n",outputs,invalids);
 for(int i=0;i<32;i++){step(126,126);step(127,127,false);}
 for(int i=0;i<32;i++)step(254,126);
 for(int i=0;i<32;i++)step((i&1)?254:126,126);
 flush();
 for(int k=0;k<=35;k++){for(int j=0;j<k;j++)step(127,11);step(0,0,true,false);for(int j=0;j<32;j++)step(1,1);flush();}
 for(int j=0;j<10000*32;j++){if((rng()&3)==0)step(127,127,false);int a=rng()&255,b=rng()&255;step(a,b);}
 flush();printf("control and random done, cumulative dots %d\n",outputs);
 ifstream f("qk.bin",ios::binary);int prev=outputs;
 for(int i=0;i<152*2;i++){
  int q[512],k[512];
  for(auto array:{q,k})for(int j=0;j<512;j++){
    int c=f.get();if(c<0)return 2;array[j]=c;
  }
  for(int r=0;r<16;r++)for(int c=0;c<16;c++)for(int j=0;j<32;j++)step(q[r*32+j],k[c*32+j]);
 }
 flush(); if(outputs-prev!=77824||f.get()!=-1)return 3;
 printf("PASS all 3 modes, cycles %d, encoder checks %d, total dots %d, dataset direct + midpoint dots %d\n",n,enc_checks,outputs,outputs-prev);
}
