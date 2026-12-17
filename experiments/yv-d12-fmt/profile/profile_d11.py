"""Probe transient memory boundaries of D11's generated C without changing production.
Linux/glibc; run from a disposable folder with D11 source tree and D11 yavo executable.
Paths passed in argv are not recorded; only data/digest are recorded.
"""
from pathlib import Path
import hashlib, json, subprocess, sys, runpy
root = Path(sys.argv[1]).resolve()
binary = Path(sys.argv[2]).resolve()
seed = root/'selfhost/seed/yavo-selfhost.c'
src = seed.read_text()
sha = lambda x: hashlib.sha256(x).hexdigest()
assert sha(src.encode())=='dabe7311cfa1b5c505ee2e89de4ccddcec8f78e25821cd4d4ba3cc8d3e946c50'
assert sha(binary.read_bytes())=='a7bda2d4c45927f6b49425fdc0d0f31e596587b346a71cbe145cc42eaa29f3f6'
fixture = runpy.run_path(str(root/'experiments/yv-d11-fmt/perf/run.py'))['generated'](8192)
Path('d11.yv').write_bytes(fixture)
def add(key,probe):
    global src
    assert src.count(key)==1,key
    src=src.replace(key,key+'\n'+probe)
add('#include "yavo_rt.h"',r'''
#include <malloc.h>
static unsigned long get_rss(void) {
    char buf[128]; int fd=open("/proc/self/statm",O_RDONLY);
    if(fd<0) abort(); ssize_t got=read(fd,buf,127); close(fd);
    if(got<0) abort(); buf[got]=0;
    unsigned long pages=0; if(sscanf(buf,"%*u %lu",&pages)!=1) abort();
    return pages*(unsigned long)sysconf(_SC_PAGESIZE)/1024;
}
static void probe(const char *stage) {
    struct rusage r; getrusage(RUSAGE_SELF,&r);
    struct mallinfo2 m=mallinfo2();
    fprintf(stderr,"{\"stage\":\"%s\",\"rss_kib\":%lu,\"hi_kib\":%ld,\"glibc_live_plus_mmap_bytes\":%zu,\"glibc_free_heap_bytes\":%zu}\n",
        stage,get_rss(),r.ru_maxrss,m.uordblks+m.hblkhd,m.fordblks);
}
#define SIZES(v,ty,label) fprintf(stderr,"{\"name\":\"%s\",\"len\":%ld,\"capacity\":%ld,\"elem_bytes\":%zu,\"vector_used_bytes\":%zu,\"vector_reserved_bytes\":%zu}\n",label,(long)(v).len,(long)(v).cap,sizeof(ty),(v).len*sizeof(ty),(v).cap*sizeof(ty))
''')
add('yv_str t_44954 = v_169553;','probe("source"); SIZES(v_169570,char,"source");')
add('yv_vec v_169304 = t_44895;',r'''
probe("lex_done");
SIZES(v_169304,sh_type_6,"token");
{
  size_t live=0,cap=0,alloc=0,count=0;
  for (long i=0;i<v_169304.len;i++){
    yv_string t=((sh_type_6*)v_169304.ptr)[i].f_1;
    if(t.ptr){live+=t.len;cap+=t.cap;alloc+=malloc_usable_size(t.ptr);count++;}
  }
  fprintf(stderr,"{\"name\":\"token_text\",\"count\":%zu,\"len\":%zu,\"capacity\":%zu,\"usable_bytes\":%zu}\n",count,live,cap,alloc);
}
''')
add('sh_type_29 t_44900 = sh_fn_127(v_169304);',r'''
probe("ast_live");
SIZES(t_44900.f_0,sh_type_18,"expressions");
SIZES(t_44900.f_1,sh_type_24,"statements");
SIZES(t_44900.f_4,int64_t,"lists");
SIZES(t_44900.f_18,int64_t,"name_tokens");
''')
add('sh_drop_29(&(t_44900));','probe("ast_dropped");')
add('yv_vec v_169384 = t_44906;','probe("atoms_live"); SIZES(v_169384,int64_t[3],"atoms");')
add('sh_result_13 t_44908 = sh_fn_803(t_44907, v_169384);','probe("rendered"); SIZES(t_44908.val,char,"output");')
add('yv_string v_169608 = t_44957;','probe("atoms_dropped");')
add('bool t_44966 = (!t_44965);','probe("verified");')
add('yv_string_drop(&(v_169570));\nreturn return_44979;', '/* end */')
add('yv_string_drop(&(v_169570));\nreturn return_44974;', '/* end */')
for n in ['44974','44979']:
    src=src.replace('return return_'+n+';', 'probe("file_dropped"); return return_'+n+';')
Path('probe.c').write_text(src)
flags=['-std=c17','-DYV_ALLOC_CHECK','-fno-strict-aliasing','-O0','-s']
subprocess.run(['gcc',*flags,'-I',root/'compiler/runtime','probe.c','-o','probe','-lm','-pthread'],check=True)
result={'schema':'d12-d11-allocations/1','probe':'gcc instrumented generated C: attribution only, not a performance result',
        'flags':flags,'d11_sha256':sha(binary.read_bytes()),'c_sha256':sha(seed.read_bytes()),'cases':{}}
for name,path,count in [('generated-8192','d11.yv',1),('real_codegen',str(root/'selfhost/codegen.yv'),1),('batch_4','d11.yv',4)]:
    args=['fmt',path] if count==1 else ['fmt','--check']+[path]*count
    ref=subprocess.run([binary,*args],capture_output=True,check=True)
    proc=subprocess.run(['./probe',*args],capture_output=True,check=True)
    assert not ref.stderr and ref.stdout==proc.stdout
    result['cases'][name]={'bytes':Path(path).stat().st_size,'sha256':sha(Path(path).read_bytes()),'same_stdout':True,'stdout_sha256':sha(ref.stdout),'events':[json.loads(x) for x in proc.stderr.splitlines()]}
Path('profile-linux-x64.json').write_text(json.dumps(result,indent=2)+'\n')
print(result['cases']['generated-8192'])
