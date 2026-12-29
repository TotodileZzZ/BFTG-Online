/*
    BFTG-Online.asi - Power Rangers: Battle for the Grid (Steam, 64 bits)

    Leva o login do jogo para o nosso servidor sem mudar nenhum arquivo do jogo nem o hosts.
    Mesmo truque do plugin do PS4: quando o jogo abre o global-metadata.dat, entregamos uma
    copia com o endereco de server.txt (na mesma pasta do .asi). Sem server.txt, nada muda.

    Carregado pelo Ultimate ASI Loader. Registro em BFTG-Online.log.
*/
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <wchar.h>
#include "../plugin/source/endereco.h"

typedef HANDLE (WINAPI *createfile_t)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
static createfile_t g_real;
static wchar_t g_pasta[MAX_PATH], g_copia[MAX_PATH + 32];
static char g_server[32], g_buf[256 * 1024];
static SRWLOCK g_trava = SRWLOCK_INIT;
static int g_pronta;

static void lg(const char *fmt, ...)
{
    char m[512]; wchar_t p[MAX_PATH + 32]; SYSTEMTIME t; DWORD w;
    GetLocalTime(&t);
    int n = snprintf(m, sizeof(m), "%02d:%02d:%02d ", t.wHour, t.wMinute, t.wSecond);
    va_list a; va_start(a, fmt); int k = vsnprintf(m + n, sizeof(m) - n - 2, fmt, a); va_end(a);
    if (k < 0) return;
    n = (int)strlen(m); m[n++] = '\r'; m[n++] = '\n';
    swprintf(p, sizeof(p) / sizeof(*p), L"%lsBFTG-Online.log", g_pasta);
    HANDLE h = g_real(p, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h != INVALID_HANDLE_VALUE) { WriteFile(h, m, (DWORD)n, &w, NULL); CloseHandle(h); }
}

static long le_h(void *c, void *b, size_t n)          { DWORD r; return ReadFile(*(HANDLE *)c, b, (DWORD)n, &r, NULL) ? (long)r : -1; }
static long grava_h(void *c, const void *b, size_t n) { DWORD r; return WriteFile(*(HANDLE *)c, b, (DWORD)n, &r, NULL) ? (long)r : -1; }

static int ler_server(void)
{
    wchar_t p[MAX_PATH + 32]; char t[64]; DWORD n = 0;
    swprintf(p, sizeof(p) / sizeof(*p), L"%lsserver.txt", g_pasta);
    HANDLE h = g_real(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) { lg("sem server.txt: login continua no endereco original"); return 0; }
    ReadFile(h, t, sizeof(t) - 1, &n, NULL); CloseHandle(h); t[n] = 0;
    char *q = t;
    if (!memcmp(q, "\xEF\xBB\xBF", 3)) q += 3;                 /* o Bloco de Notas pode gravar esta marca */
    q += strspn(q, " \t\r\n"); q[strcspn(q, " \t\r\n")] = 0;
    if (!endereco_valido(q)) { lg("server.txt invalido: use so o IP ou o nome, ate 24 letras"); return 0; }
    strcpy(g_server, q);
    return 1;
}

static int fazer_copia(const wchar_t *path)
{
    HANDLE a = g_real(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL), b;
    if (a == INVALID_HANDLE_VALUE) { lg("nao abri o arquivo do jogo: erro %lu", GetLastError()); return 0; }
    swprintf(g_copia, sizeof(g_copia) / sizeof(*g_copia), L"%lsmetadata_trocado.dat", g_pasta);
    b = g_real(g_copia, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (b == INVALID_HANDLE_VALUE) { lg("nao criei a copia: erro %lu", GetLastError()); CloseHandle(a); return 0; }
    int t = endereco_copiar(g_server, le_h, &a, grava_h, &b, g_buf, sizeof(g_buf));
    CloseHandle(a); CloseHandle(b);
    lg("%d troca(s) para %s%s", t, g_server, t == 1 ? "" : " (esperava 1: o arquivo do jogo e o original?)");
    return t == 1;
}

static HANDLE WINAPI createfile_hook(LPCWSTR path, DWORD acesso, DWORD junto, LPSECURITY_ATTRIBUTES sa, DWORD modo, DWORD attr, HANDLE molde)
{
    static const wchar_t alvo[] = L"global-metadata.dat";
    size_t n = path ? wcslen(path) : 0, k = sizeof(alvo) / sizeof(*alvo) - 1;
    if (n >= k && _wcsicmp(path + n - k, alvo) == 0 && !(acesso & (GENERIC_WRITE | GENERIC_ALL))) {
        AcquireSRWLockExclusive(&g_trava);
        if (!g_pronta) g_pronta = fazer_copia(path);
        ReleaseSRWLockExclusive(&g_trava);
        if (g_pronta) path = g_copia;
    }
    return g_real(path, acesso, junto, sa, modo, attr, molde);
}

/* No Windows 64 bits a CreateFileW do kernel32 e so um "jmp [tabela]". Trocamos essa entrada
   da tabela: vale para o jogo inteiro e nenhum codigo e reescrito. */
static void **entrada_createfile(void)
{
    unsigned char *f = (unsigned char *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "CreateFileW");
    if (!f) return NULL;
    if (f[0] == 0x48) f++;
    if (f[0] != 0xFF || f[1] != 0x25) return NULL;
    return (void **)(f + 6 + *(int *)(f + 2));
}

BOOL WINAPI DllMain(HINSTANCE eu, DWORD motivo, LPVOID r)
{
    (void)r;
    if (motivo != DLL_PROCESS_ATTACH) return TRUE;
    DisableThreadLibraryCalls(eu);
    g_real = CreateFileW;
    DWORD n = GetModuleFileNameW(eu, g_pasta, MAX_PATH);
    wchar_t *b = n && n < MAX_PATH ? wcsrchr(g_pasta, L'\\') : NULL;
    if (!b) return TRUE;
    b[1] = 0;
    lg("== BFTG-Online carregado");
    if (!ler_server()) return TRUE;
    void **e = entrada_createfile(); DWORD velho;
    if (!e || !VirtualProtect(e, sizeof(*e), PAGE_READWRITE, &velho)) { lg("nao consegui desviar a CreateFileW"); return TRUE; }
    g_real = (createfile_t)*e;
    InterlockedExchangePointer(e, (void *)createfile_hook);
    VirtualProtect(e, sizeof(*e), velho, &velho);
    lg("servidor %s", g_server);
    return TRUE;
}
