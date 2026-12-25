#include "Vtile.h"
#include <iostream>
#include <fstream>
#include <cstdint>
#include <cstdlib>
#include <random>
using namespace std;
Vtile t;
int64_t scaled(int x){int u=x&127,e=u/8;return (x>=128?-1:1)*(e?(8+u%8)*(1<<(e-1)):u);}
int cycle=0,rows=0,due=-100;
int64_t expect[8][8]={};
void tick(bool valid,uint64_t q=0,uint64_t k=0,bool rst=true){
 cycle++;t.in_valid=valid;t.rst_n=rst;t.q=q;t.k=k;t.clk=0;t.eval();t.clk=1;t.eval();
 int r=cycle-due;bool want=r>=0&&r<4;
 if(t.row_valid!=want||(want&&(t.row_id!=r||t.row_err)))exit(1);
 if(want){
  rows++;
  for(int j=0;j<4;j++){
   uint64_t got=0;
   for(int b=0;b<42;b++){int p=j*42+b;got|=uint64_t((t.row_sum[p/32]>>(p%32))&1)<<b;}
   if(got!=(uint64_t(expect[r][j])&((1ULL<<42)-1)))exit(2);
  }
 }
}
int main(){
 ifstream f("qk.bin",ios::binary);mt19937 rng(432);
 tick(false,0,0,false);
 for(int i=0;i<304;i++){
  int a[512],b[512];for(auto x:{a,b})for(int j=0;j<512;j++){x[j]=f.get();if(x[j]<0)return 3;}
  for(int r=0;r<16;r+=4)for(int c=0;c<16;c+=4){
   for(int d=0;d<32;d++){
    uint64_t q=0,k=0;
    for(int j=0;j<4;j++){q|=uint64_t(a[(r+j)*32+d])<<(8*j);k|=uint64_t(b[(c+j)*32+d])<<(8*j);}
    if(i%2&&rng()%4==0)tick(false);
    tick(true,q,k);
   }
   due=cycle+4;
   for(int x=0;x<4;x++)for(int y=0;y<4;y++){
    expect[x][y]=0;
    for(int d=0;d<32;d++)expect[x][y]+=scaled(a[(r+x)*32+d])*scaled(b[(c+y)*32+d]);
   }
  }
 }
 for(int i=0;i<14;i++)tick(false);
 if(rows!=19456)return 4;
 cout<<"PASS tile4 cycles "<<cycle<<", rows "<<rows<<", dots "<<4*rows<<endl;
}
