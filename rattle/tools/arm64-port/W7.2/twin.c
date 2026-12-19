#include <math.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
static uint64_t bd(double d){uint64_t b;memcpy(&b,&d,8);return b;}
static uint32_t bf(float f){uint32_t b;memcpy(&b,&f,4);return b;}
int main(void){
  volatile double a=1e300,b=3.0,c=-4.0,d=2.0,e=5e-324,f=1e-320,g=0x1.fffffffffffffp1023,h=0x1p-1074*3;
  volatile float fa=1e30f,fb=7.0f,fc=-0x1.fffffep127f,fd=0x1p-149f*5;
  printf("rem 1e300 3: %#llx\n",(unsigned long long)bd(fmod(a,b))); printf("rem 1e300 7: %#llx\n",(unsigned long long)bd(fmod(a,7.0)));
  printf("rem -4 2: %#llx\n",(unsigned long long)bd(fmod(c,d)));
  printf("rem 5e-324 1e-320: %#llx\n",(unsigned long long)bd(fmod(e,f)));
  printf("rem 1e-320 3*2^-1074: %#llx\n",(unsigned long long)bd(fmod(f,h)));
  printf("rem max 3: %#llx\n",(unsigned long long)bd(fmod(g,b)));
  printf("remf 1e30 7: %#x\n",bf(fmodf(fa,fb)));
  printf("remf -max 5*2^-149: %#x\n",bf(fmodf(fc,fd)));
  volatile double p=0.1,q=10.0,r=-1.0; volatile float pf=0.1f,qf=10.0f,rf=-1.0f;
  printf("fma: %#llx\n",(unsigned long long)bd(fma(p,q,r)));
  printf("fmaf: %#x\n",bf(fmaf(pf,qf,rf)));
  printf("round 0.49999999999999994: %#llx\n",(unsigned long long)bd(round(0.49999999999999994)));
  unsigned __int128 m=~(unsigned __int128)0, t=((unsigned __int128)1<<64)+2049;
  __int128 mn=(__int128)((unsigned __int128)1<<127);
  printf("u128max f64: %#llx\n",(unsigned long long)bd((double)m));
  printf("u128max f32: %#x\n",bf((float)m));
  printf("2^64+2049 f64: %#llx\n",(unsigned long long)bd((double)t));
  printf("i128min f64: %#llx\n",(unsigned long long)bd((double)mn));
  volatile double big=1e30; unsigned __int128 u=(unsigned __int128)big;
  printf("1e30 u128: hi %#llx lo %#llx\n",(unsigned long long)(u>>64),(unsigned long long)u);
  volatile float f38=3.0e38f; unsigned __int128 u2=(unsigned __int128)f38;
  printf("3e38f u128: hi %#llx lo %#llx\n",(unsigned long long)(u2>>64),(unsigned long long)u2);
  return 0;
}
