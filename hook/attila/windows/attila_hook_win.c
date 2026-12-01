/* attila_hook (Windows): bridge between Total War: Attila land battles and the external AI process
 * (rome_ai.server).
 *
 * Loaded by the game as dinput8.dll: empire.retail.dll imports DINPUT8.dll, and calls are forwarded to the system
 * DLL. A background thread talks newline-delimited JSON over TCP to 127.0.0.1:7777.
 *
 * Nothing is patched unless the link stamp of empire.retail.dll, which holds the game code, is the analysed build.
 * Env:
 *   ROME_AI_PORT  server port (default 7777)
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define EXPECTED_STAMP 0x69ce1786u

static uintptr_t g_base; /* load address of empire.retail.dll (ASLR) */
static char g_dir[MAX_PATH];
static CRITICAL_SECTION g_log_lock;

static void logf_(const char *fmt, ...) {
    char path[MAX_PATH + 32];
    snprintf(path, sizeof path, "%s\\rome_ai_hook.log", g_dir);
    EnterCriticalSection(&g_log_lock);
    FILE *f = fopen(path, "a");
    if (f) {
        SYSTEMTIME t;
        GetLocalTime(&t);
        fprintf(f, "[%02u:%02u:%02u.%03u] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
        va_list ap;
        va_start(ap, fmt);
        vfprintf(f, fmt, ap);
        va_end(ap);
        fputc('\n', f);
        fclose(f);
    }
    LeaveCriticalSection(&g_log_lock);
}

typedef struct msg { struct msg *next; char *line; } msg;
typedef struct { msg *head, *tail; CRITICAL_SECTION mu; } queue;

static queue g_in, g_out;

static void q_push(queue *q, char *line) {
    msg *m = malloc(sizeof *m);
    m->next = NULL;
    m->line = line;
    EnterCriticalSection(&q->mu);
    if (q->tail) q->tail->next = m; else q->head = m;
    q->tail = m;
    LeaveCriticalSection(&q->mu);
}

static char *q_pop(queue *q) {
    EnterCriticalSection(&q->mu);
    msg *m = q->head;
    if (m) {
        q->head = m->next;
        if (!q->head) q->tail = NULL;
    }
    LeaveCriticalSection(&q->mu);
    if (!m) return NULL;
    char *l = m->line;
    free(m);
    return l;
}

static volatile bool g_connected;

/* The hello carries no exe: the server would look for Rome's data files next to it. */
static const char HELLO[] = "{\"type\":\"hello\",\"version\":1,\"game\":\"attila\"}\n";

static DWORD WINAPI net_thread(LPVOID arg) {
    (void)arg;
    int port = getenv("ROME_AI_PORT") ? atoi(getenv("ROME_AI_PORT")) : 7777;
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    for (;;) {
        SOCKET fd = socket(AF_INET, SOCK_STREAM, 0);
        struct sockaddr_in sa = {.sin_family = AF_INET, .sin_port = htons((u_short)port)};
        sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (fd == INVALID_SOCKET || connect(fd, (struct sockaddr *)&sa, sizeof sa) != 0) {
            if (fd != INVALID_SOCKET) closesocket(fd);
            Sleep(2000);
            continue;
        }
        BOOL one = TRUE;
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof one);
        u_long nb = 1;
        ioctlsocket(fd, FIONBIO, &nb);
        logf_("connected to AI server on port %d", port);
        send(fd, HELLO, (int)sizeof HELLO - 1, 0);
        g_connected = true;

        char rbuf[1 << 16];
        size_t rlen = 0;
        bool alive = true;
        while (alive) {
            char *out;
            while ((out = q_pop(&g_out))) {
                size_t n = strlen(out), off = 0;
                while (off < n) {
                    int w = send(fd, out + off, (int)(n - off), 0);
                    if (w > 0) off += (size_t)w;
                    else if (w < 0 && WSAGetLastError() == WSAEWOULDBLOCK) Sleep(1);
                    else { alive = false; break; }
                }
                free(out);
            }
            int r = recv(fd, rbuf + rlen, (int)(sizeof rbuf - 1 - rlen), 0);
            if (r == 0) alive = false;
            else if (r > 0) {
                rlen += (size_t)r;
                rbuf[rlen] = 0;
                char *start = rbuf, *nl;
                while ((nl = strchr(start, '\n'))) {
                    *nl = 0;
                    if (nl > start) q_push(&g_in, strdup(start));
                    start = nl + 1;
                }
                rlen -= (size_t)(start - rbuf);
                memmove(rbuf, start, rlen);
                if (rlen >= sizeof rbuf - 1) rlen = 0; /* oversized line: drop */
            } else if (WSAGetLastError() != WSAEWOULDBLOCK) alive = false;
            else Sleep(5);
        }
        g_connected = false;
        closesocket(fd);
        logf_("disconnected from AI server");
        Sleep(1000);
    }
    return 0;
}

static bool build_matches(void) {
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)g_base;
    const IMAGE_NT_HEADERS32 *nt = (const IMAGE_NT_HEADERS32 *)(g_base + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != EXPECTED_STAMP) {
        logf_("unknown build of empire.retail.dll: link stamp %#lx, expected %#x - hook disabled",
              (unsigned long)nt->FileHeader.TimeDateStamp, EXPECTED_STAMP);
        return false;
    }
    return true;
}

static HMODULE g_real_dinput8;

static FARPROC real_dinput8(const char *name) {
    if (!g_real_dinput8) {
        char path[MAX_PATH];
        GetSystemDirectoryA(path, sizeof path);
        strncat(path, "\\dinput8.dll", sizeof path - strlen(path) - 1);
        g_real_dinput8 = LoadLibraryA(path);
    }
    return g_real_dinput8 ? GetProcAddress(g_real_dinput8, name) : NULL;
}

typedef HRESULT(WINAPI *dinput8_create_fn)(HINSTANCE, DWORD, REFIID, LPVOID *, LPVOID);
__declspec(dllexport) HRESULT WINAPI DirectInput8Create(HINSTANCE inst, DWORD ver, REFIID riid, LPVOID *out, LPVOID outer) {
    dinput8_create_fn f = (dinput8_create_fn)real_dinput8("DirectInput8Create");
    return f ? f(inst, ver, riid, out, outer) : E_FAIL;
}
typedef HRESULT(WINAPI *hr_void_fn)(void);
__declspec(dllexport) HRESULT WINAPI DllCanUnloadNow(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllCanUnloadNow");
    return f ? f() : S_FALSE;
}
typedef HRESULT(WINAPI *get_class_fn)(REFCLSID, REFIID, LPVOID *);
__declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID c, REFIID r, LPVOID *o) {
    get_class_fn f = (get_class_fn)real_dinput8("DllGetClassObject");
    return f ? f(c, r, o) : E_FAIL;
}
__declspec(dllexport) HRESULT WINAPI DllRegisterServer(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllRegisterServer");
    return f ? f() : E_FAIL;
}
__declspec(dllexport) HRESULT WINAPI DllUnregisterServer(void) {
    hr_void_fn f = (hr_void_fn)real_dinput8("DllUnregisterServer");
    return f ? f() : E_FAIL;
}

/* CreateThread is safe inside DllMain because nothing waits for the thread. */
BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(inst);
    InitializeCriticalSection(&g_log_lock);
    InitializeCriticalSection(&g_in.mu);
    InitializeCriticalSection(&g_out.mu);
    GetModuleFileNameA(inst, g_dir, sizeof g_dir);
    char *slash = strrchr(g_dir, '\\');
    if (slash) *slash = 0;
    g_base = (uintptr_t)GetModuleHandleA("empire.retail.dll");
    if (!g_base) return TRUE; /* loaded by another program, such as the launcher */
    logf_("attila_hook loaded (pid %lu), empire.retail.dll at %#lx", GetCurrentProcessId(), (unsigned long)g_base);
    if (!build_matches()) return TRUE;
    CloseHandle(CreateThread(NULL, 0, net_thread, NULL, 0, NULL));
    return TRUE;
}
