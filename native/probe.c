#include <windows.h>
__declspec(dllexport) __declspec(noinline) int probe_leaf(void) {
    ULONG_PTR info[2]={1,0};
    RaiseException(EXCEPTION_ACCESS_VIOLATION,0,2,info);
    return 0;
}
__declspec(dllexport) __declspec(noinline) int probe_outer(void) {
    __try {return probe_leaf()+1;}
    __except(GetExceptionCode()==EXCEPTION_ACCESS_VIOLATION ?
             EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {return 42;}
}
