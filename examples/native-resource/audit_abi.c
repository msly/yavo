/* Fixed-width direct C ABI probe, runtime plus independent immutable group. */
#include "yavo_rt.h"
_Static_assert(sizeof(uint64_t)==8 && sizeof(int32_t)==4 && sizeof(void*)==8, "fixed-width ABI");
#ifdef _WIN32
_Static_assert(sizeof(unsigned long)==4, "LLP64");
#else
_Static_assert(sizeof(unsigned long)==8, "LP64");
#endif
static int opens,drops,calls;
static int32_t open_fixture(const uint8_t *src,uint64_t len,void **state) {
    if(!len) return -8;
    *state=malloc(8);
    if(!*state) return -9;
    *(uint64_t*)*state=src[0];
    opens++;
    return src[0]==255 ? -7 : 0;
}
static int32_t apply_fixture(void *state,const uint8_t *src,uint64_t len,uint8_t *dst,uint64_t cap,uint64_t *written) {
    if(len>cap) return -6;
    calls++;
    for(uint64_t i=0;i<len;i++)dst[i]=(uint8_t)(src[i]+*(uint64_t*)state);
    *written=len;return 0;
}
static void drop_fixture(void *state) { drops++;free(state); }
static const yv_native_resource_ops group={open_fixture,apply_fixture,drop_fixture};
static const yv_native_resource_ops other={open_fixture,apply_fixture,drop_fixture};
#define CHECK(x) do { if(!(x)) abort(); } while(0)
int main(void) {
    yv_rt_init("resource abi");
    bool has=false;
    yv_native_resource slot={0};
    uint8_t value=255;
    yv_vec input={&value,1,1}, out={0};
    int64_t code=0,written=-1;
    CHECK(yv_native_resource_open(&group,input,&has,&slot,&code,1,1)==2 && code==-7 && !has && !slot.state);
    CHECK(opens==1 && drops==1);
    value=3;
    CHECK(yv_native_resource_open(&group,input,&has,&slot,&code,1,1)==0 && has);
    CHECK(yv_native_resource_open(&group,input,&has,&slot,&code,1,1)==4 && opens==2);
    CHECK(yv_native_resource_apply(&other,&slot,input,&out,1,&written,&code,1,1)==4 && calls==0 && out.len==0);
    CHECK(yv_native_resource_apply(&group,&slot,input,&out,1,&written,&code,1,1)==0 && written==1 && ((uint8_t*)out.ptr)[0]==6);
    yv_vec overlap={out.ptr,1,1};
    CHECK(yv_native_resource_apply(&group,&slot,overlap,&out,1,&written,&code,1,1)==1 && calls==1);
    yv_native_resource_drop(&slot);
    yv_native_resource_drop(&slot); /* Same zeroed descriptor only; not a freed alias. */
    CHECK(opens==drops && !slot.state && !slot.ops);
    yv_vec_free(&out);
    puts("native resource ABI passed");
    return yv_rt_exit();
}
