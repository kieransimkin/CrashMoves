// x64 Windows only. Observe the original context without changing exception handling.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <psapi.h>
#include <stdio.h>
#include <stdint.h>

static HANDLE output;
static volatile LONG busy, count;
static char line[1024];
static WCHAR path[1024];
static void emit(void) {
    DWORD written;
    WriteFile(output, line, (DWORD)strlen(line), &written, NULL);
}

// Only name exact exported entry points. Never guess the nearest unrelated export.
static const char *entry_name(BYTE *base, IMAGE_NT_HEADERS *nt, DWORD rva) {
    IMAGE_DATA_DIRECTORY d=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if (!d.VirtualAddress || !rva) return "";
    IMAGE_EXPORT_DIRECTORY *ex=(void *)(base+d.VirtualAddress);
    DWORD *fn=(void *)(base+ex->AddressOfFunctions), *names=(void *)(base+ex->AddressOfNames);
    WORD *ord=(void *)(base+ex->AddressOfNameOrdinals);
    for (DWORD i=0;i<ex->NumberOfNames && i<65536;i++)
        if (ord[i]<ex->NumberOfFunctions && fn[ord[i]]==rva)
            return (const char *)(base+names[i]);
    return "";
}

static void frame(unsigned n, DWORD64 pc, DWORD64 image, PRUNTIME_FUNCTION fn) {
    MEMORY_BASIC_INFORMATION mem;
    _snprintf_s(line,sizeof line,_TRUNCATE,"  #%02u 0x%llx [unknown]\n",n,pc);
    __try {
        if (VirtualQuery((void*)pc,&mem,sizeof mem) && mem.Type==MEM_IMAGE) {
            BYTE *base=mem.AllocationBase;
            IMAGE_NT_HEADERS *nt=(void *)(base+((IMAGE_DOS_HEADER*)base)->e_lfanew);
            DWORD len=GetMappedFileNameW(GetCurrentProcess(),base,path,1023);
            path[len]=0;
            while (len && path[len-1]!=L'\\') len--;
            char name[320]="?";
            if (path[len]) WideCharToMultiByte(CP_UTF8,0,path+len,-1,name,sizeof(name)-1,NULL,NULL);
            DWORD start=(fn && image==(DWORD64)base)?fn->BeginAddress:0;
            _snprintf_s(line,sizeof line,_TRUNCATE,
                "  #%02u 0x%llx %s+0x%llx (PE %08lx size %lx) function RVA 0x%lx %.160s\n",
                n,pc,name,pc-(DWORD64)base,nt->FileHeader.TimeDateStamp,
                nt->OptionalHeader.SizeOfImage,start,entry_name(base,nt,start));
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
    emit();
}

static LONG CALLBACK observe(EXCEPTION_POINTERS *ep) {
    DWORD code=ep->ExceptionRecord->ExceptionCode;
    if (code!=EXCEPTION_ACCESS_VIOLATION && code!=EXCEPTION_IN_PAGE_ERROR &&
        code!=EXCEPTION_ILLEGAL_INSTRUCTION && code!=EXCEPTION_INT_DIVIDE_BY_ZERO &&
        code!=EXCEPTION_PRIV_INSTRUCTION && code!=EXCEPTION_NONCONTINUABLE_EXCEPTION)
        return EXCEPTION_CONTINUE_SEARCH;
    if (InterlockedCompareExchange(&busy,1,0)) return EXCEPTION_CONTINUE_SEARCH;
    DWORD saved=GetLastError();
    __try {
        if (++count<=32) {
            CONTEXT ctx=*ep->ContextRecord;
            ULONG_PTR op=ep->ExceptionRecord->NumberParameters ? ep->ExceptionRecord->ExceptionInformation[0] : 99;
            _snprintf_s(line,sizeof line,_TRUNCATE,
                "\nNative x64 first-chance exception 0x%08lx pid %lu thread 0x%lx operation %s (may be handled)\n",
                code,GetCurrentProcessId(),GetCurrentThreadId(),
                code!=EXCEPTION_ACCESS_VIOLATION?"n/a":op==0?"read":op==1?"write":op==8?"execute":"unknown");
            emit();
            ULONG_PTR low,high;
            GetCurrentThreadStackLimits(&low,&high);
            for (unsigned i=0;i<64 && ctx.Rip;i++) {
                DWORD64 image=0,sp=ctx.Rsp,establisher=0;
                void *data=NULL;
                PRUNTIME_FUNCTION fn=RtlLookupFunctionEntry(ctx.Rip,&image,NULL);
                frame(i,ctx.Rip,image,fn);
                if (sp<low || sp>high-8) break;
                if (fn) RtlVirtualUnwind(UNW_FLAG_NHANDLER,image,ctx.Rip,fn,&ctx,&data,&establisher,NULL);
                else {ctx.Rip=*(DWORD64*)sp; ctx.Rsp+=8;}
                if (ctx.Rsp<=sp || ctx.Rsp>high) break;
            }
        }
    } __except(EXCEPTION_EXECUTE_HANDLER) {}
    InterlockedExchange(&busy,0);
    SetLastError(saved);
    return EXCEPTION_CONTINUE_SEARCH;
}

__declspec(dllexport) int start_watch(HANDLE dest) {
    HMODULE self;
    if (output || !GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
        GET_MODULE_HANDLE_EX_FLAG_PIN,(LPCWSTR)&start_watch,&self)) return 0;
    if (!DuplicateHandle(GetCurrentProcess(),dest,GetCurrentProcess(),&output,
                         0,FALSE,DUPLICATE_SAME_ACCESS)) return 0;
    if (AddVectoredExceptionHandler(1,observe)) return 1;
    CloseHandle(output);
    output=NULL;
    return 0;
}
