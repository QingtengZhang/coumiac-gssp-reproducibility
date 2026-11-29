/* Mesh footprint rasterizer. Pixel-center sampling of the union
   of XY triangle projections; no depth test and no repeated LOD surfaces. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "openctm.h"

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

typedef struct { const unsigned char *data; size_t size,pos; } Source;
static CTMuint CTMCALL memory_read(void *dst,CTMuint count,void *user){
 Source*s=(Source*)user;size_t n=count;if(n>s->size-s->pos)n=s->size-s->pos;
 memcpy(dst,s->data+s->pos,n);s->pos+=n;return (CTMuint)n;
}
EXPORT CTMcontext load_ctm_memory(const unsigned char *data,size_t n){
 CTMcontext c=ctmNewContext(CTM_IMPORT);Source s={data,n,0};ctmLoadCustom(c,memory_read,&s);
 if(ctmGetError(c)!=CTM_NONE){ctmFreeContext(c);return NULL;}return c;
}
EXPORT void raster_mesh_indexed(unsigned char*mask,int width,int height,
 double ox,double oy,double step,const float*v,const void*idx,uint32_t nt,int indexwidth){
 for(uint32_t it=0;it<nt;it++){
  double x[3],y[3];
  for(int k=0;k<3;k++){uint32_t at=it*3+k;
   uint32_t id=indexwidth==4?((const uint32_t*)idx)[at]:indexwidth==2?((const uint16_t*)idx)[at]:((const uint8_t*)idx)[at];
   x[k]=(v[id*3]-ox)/step;y[k]=(v[id*3+1]-oy)/step;}
  double det=(x[1]-x[0])*(y[2]-y[0])-(x[2]-x[0])*(y[1]-y[0]);
  if(fabs(det)<1e-16)continue; /* A vertical/degenerate face has no XY area. */
  double ymin=fmin(y[0],fmin(y[1],y[2])),ymax=fmax(y[0],fmax(y[1],y[2]));
  int j0=(int)ceil(ymin-.5),j1=(int)floor(ymax-.5);if(j0<0)j0=0;if(j1>=height)j1=height-1;
  if(j0>j1)continue;
  for(int j=j0;j<=j1;j++){
   double yy=j+.5,xx[3];int n=0;
   for(int k=0;k<3;k++){int l=(k+1)%3;
    if((y[k]<=yy&&yy<y[l])||(y[l]<=yy&&yy<y[k]))xx[n++]=x[k]+(yy-y[k])*(x[l]-x[k])/(y[l]-y[k]);
   }
   if(n<2)continue;
   double xmin=fmin(xx[0],xx[1]),xmax=fmax(xx[0],xx[1]);
   int i0=(int)ceil(xmin-.5),i1=(int)floor(xmax-.5);if(i0<0)i0=0;if(i1>=width)i1=width-1;
   if(i1>=i0)memset(mask+(size_t)j*width+i0,1,(size_t)(i1-i0+1));
  }
 }
}
EXPORT void raster_mesh(unsigned char*mask,int width,int height,
 double ox,double oy,double step,const float*v,const uint32_t*idx,uint32_t nt){
 raster_mesh_indexed(mask,width,height,ox,oy,step,v,idx,nt,4);
}
