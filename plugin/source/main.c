/*
    main.c - BFTG-Plus (Power Rangers: Battle for the Grid, PS4)

    1) Libera a checagem de PlayStation Plus DENTRO do processo do jogo, para a conta
       (PSN real, sem Plus) entrar no online.
    2) Leva o login para o nosso servidor (endereco em /data/GoldHEN/BFTG/server.txt).

    Mesmo truque do plugin do Rivals (np_gates.c / InitNpPlusOnly), mas aqui por
    SIMBOLO (nao por endereco fixo do eboot): resolvemos sceNpCheckPlus e
    sceNpPollAsync no libSceNpManager e instalamos um detour (GoldHEN_Hook).

    O PS Plus e checado de forma ASSINCRONA:
      reqId = sceNpCreateAsyncRequest("NpManager");
      sceNpCheckPlus(reqId, param, &result);     // result.authorized lido depois
      ... sceNpPollAsync(reqId, &res) ...         // quando termina, le authorized
    No modo "PSN real", o poll e verdadeiro e a Sony responde "sem Plus". Entao
    lembramos o reqId do CheckPlus e, quando o poll DAQUELE reqId termina, forcamos
    res=0 (sucesso) e authorized=1. Todos os outros pedidos NP passam intactos.

    Carrega por module_start (GoldHEN). Mirar so o BFTG pelo plugins.ini.
*/
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <string.h>
#include <stdarg.h>
#include <stdio.h>
#include <fcntl.h>
int *__error(void);      /* errno do libkernel */
#include <unistd.h>
#include <GoldHEN/Common.h>
#include <GoldHEN/Utilities.h>
#include <GoldHEN/Detour.h>
#include <GoldHEN/HDE64.h>
#include <orbis/libkernel.h>
#include "endereco.h"

#define attr_public __attribute__((visibility("default")))
/* GoldHEN do PS4 entra com a pilha 8 bytes fora do alinhamento de 16; sem isto o
   compilador usa movaps e derruba o jogo. */
#define ENTRADA attr_public __attribute__((force_align_arg_pointer))

#define BFTG_DIR "/data/GoldHEN/BFTG"
#define LOGFILE  BFTG_DIR "/plugin.log"

/* _open do libkernel: a chamada de verdade, que o plugin nunca desvia. Sem ela (NULL) usamos open. */
typedef int (*open_t)(const char *, int, ...);
static open_t g_open_real = NULL;
static int abrir_posix(const char *path, int flags, int mode)
{
    return g_open_real ? g_open_real(path, flags, mode) : open(path, flags, mode);
}

static void lg(const char *fmt, ...)
{
    char m[256];
    va_list ap; va_start(ap, fmt);
    vsnprintf(m, sizeof(m), fmt, ap); va_end(ap);
    klog("[BFTG-Plus] %s\n", m);
    int fd = abrir_posix(LOGFILE, O_WRONLY | O_CREAT | O_APPEND, 0777);
    if (fd >= 0) { write(fd, m, strlen(m)); write(fd, "\n", 1); close(fd); }
}

static void notificar(const char *texto)
{
    OrbisNotificationRequest r;
    memset(&r, 0, sizeof(r));
    r.targetId = -1;
    r.useIconImageUri = 1;
    strncpy(r.message, texto, sizeof(r.message) - 1);
    strncpy(r.iconUri, "cxml://psnotification/tex_icon_system", sizeof(r.iconUri) - 1);
    sceKernelSendNotificationRequest(0, &r, sizeof(r), 0);
}

/* ---- resolucao de simbolo num modulo ja carregado do jogo ---- */
static int32_t achar_modulo(const char *nome)
{
    OrbisKernelModuleInfoEx info;
    for (int i = 0; i < 1024; i++) {
        memset(&info, 0, sizeof(info));
        info.size = sizeof(info);
        if (sceKernelGetModuleInfoInternal(i, &info) < 0) continue;
        if (strcmp(info.name, nome) == 0) return i;
    }
    return -1;
}

static void *resolver(const char *modname, const char *sym)
{
    void *fn = NULL;
    int32_t h = (int32_t)sceKernelLoadStartModule(modname, 0, 0, 0, 0, 0);
    if (h > 0 && sceKernelDlsym(h, sym, &fn) == 0 && fn) return fn;
    int32_t h2 = achar_modulo(modname);
    if (h2 >= 0 && sceKernelDlsym(h2, sym, &fn) == 0 && fn) return fn;
    return NULL;
}

static const char *NP_MODS[] = {
    "libSceNpManager.sprx",
    "libSceNpManagerForToolkit.sprx",
    "libSceNpCommon.sprx",
    NULL
};

static void *resolver_qualquer(const char *sym, const char **achou)
{
    for (int i = 0; NP_MODS[i]; i++) {
        void *f = resolver(NP_MODS[i], sym);
        if (f) { if (achou) *achou = NP_MODS[i]; return f; }
    }
    return NULL;
}

/* ---- hooks ---- */
typedef int (*checkplus_t)(int32_t, const void *, void *);
typedef int (*pollasync_t)(int32_t, int32_t *);

static Detour d_check, d_poll;
static int32_t g_plus_req = -1;
static uint8_t *g_plus_res = NULL;

static int checkplus_hook(int32_t reqId, const void *param, void *result)
{
    g_plus_req = reqId;
    g_plus_res = (uint8_t *)result;
    if (result) *(uint8_t *)result = 1;     /* otimista; o poll abaixo garante */
    int r = Detour_Stub(&d_check, checkplus_t, reqId, param, result);
    lg("CheckPlus reqId=%d (real ret=%d)", reqId, r);
    return r;
}

static int pollasync_hook(int32_t reqId, int32_t *res)
{
    int r = Detour_Stub(&d_poll, pollasync_t, reqId, res);
    /* r==1 = ainda rodando; qualquer outro = terminou */
    if (reqId == g_plus_req && r != 1) {
        if (res) *res = 0;                   /* async concluido com sucesso */
        if (g_plus_res) *g_plus_res = 1;     /* AUTORIZADO (tem Plus) */
        lg("poll do Plus reqId=%d -> AUTORIZADO", reqId);
        g_plus_req = -1;
        return 0;
    }
    return r;
}

/* ---- endereco do nosso servidor ----
   O jogo so aceita certificado de verdade, entao o login vai em HTTP para o endereco
   de server.txt. Quando ele abre o global-metadata.dat, entregamos uma copia com o
   endereco trocado; os arquivos do jogo nao mudam. Sem server.txt, nada e trocado. */
#define SERVER_TXT BFTG_DIR "/server.txt"
#define COPIA      BFTG_DIR "/metadata_trocado.dat"

static Detour d_kopen, d_open;
static char g_server[32];
static char g_buf[256 * 1024];
static volatile int g_estado = 0;      /* 0 = ainda nao abriu, 1 = copiando, 2 = copia pronta, 3 = desistiu */

static long le_fd(void *c, void *b, size_t n)          { return (long)sceKernelRead(*(int *)c, b, n); }
static long grava_fd(void *c, const void *b, size_t n) { return (long)sceKernelWrite(*(int *)c, b, n); }

static bool ler_server(void)
{
    int fd = open(SERVER_TXT, O_RDONLY, 0);
    if (fd < 0) return false;
    char t[64]; int n = (int)read(fd, t, sizeof(t) - 1); close(fd);
    if (n <= 0) return false;
    t[n] = 0;
    char *p = t; while (*p == ' ' || *p == '\t') p++;
    p[strcspn(p, " \t\r\n")] = 0;
    if (!endereco_valido(p)) { lg("server.txt invalido"); return false; }
    strncpy(g_server, p, sizeof(g_server) - 1);
    return true;
}

static bool fazer_copia(const char *path)
{
    int in = abrir_posix(path, O_RDONLY, 0);
    if (in < 0) { lg("nao abri %s: 0x%08x", path, in); return false; }
    int out = abrir_posix(COPIA, O_WRONLY | O_CREAT | O_TRUNC, 0777);
    if (out < 0) { lg("nao criei a copia: 0x%08x", out); sceKernelClose(in); return false; }
    int t = endereco_copiar(g_server, le_fd, &in, grava_fd, &out, g_buf, sizeof(g_buf));
    sceKernelClose(in); sceKernelClose(out);
    lg("%s: %d troca(s) para %s", path, t, g_server);
    return t == 1;
}

/* Troca o caminho se for o arquivo dos enderecos; os outros passam iguais. */
static const char *trocar_caminho(const char *path)
{
    static const char alvo[] = "global-metadata.dat";
    size_t n = path ? strlen(path) : 0;
    if (n < sizeof(alvo) - 1 || strcmp(path + n - (sizeof(alvo) - 1), alvo) != 0) return path;
    /* O jogo tem uma copia vazia deste arquivo em Native/Data: se a troca falhar,
       tentamos de novo na proxima abertura, ate 8 vezes. */
    static int tentativas = 0;
    if (__sync_bool_compare_and_swap(&g_estado, 0, 1)) {
        bool ok = fazer_copia(path);
        if (ok) {
            char m[96];
            snprintf(m, sizeof(m), "BFTG Online: servidor %s", g_server);
            notificar(m);
        }
        g_estado = ok ? 2 : (++tentativas < 8 ? 0 : 3);
    }
    while (g_estado == 1) sceKernelUsleep(1000);
    return g_estado == 2 ? COPIA : path;
}

/* Nao chamamos o comeco original salvo pelo Detour: ele tem "call" relativo, que quebra
   quando e copiado para outro lugar. As duas fazem o mesmo que a _open; so muda o erro. */
static int kopen_hook(const char *path, int flags, OrbisKernelMode mode)
{
    int fd = abrir_posix(trocar_caminho(path), flags, mode);
    return fd >= 0 ? fd : (int)(0x80020000u + (unsigned)*__error());
}

static int open_hook(const char *path, int flags, int mode)
{
    return abrir_posix(trocar_caminho(path), flags, mode);
}

static void *no_libkernel(const char *sym)
{
    void *f = NULL;
    int32_t h = achar_modulo("libkernel.sprx");
    if (h < 0) h = 0x2001;
    return sceKernelDlsym(h, sym, &f) == 0 ? f : NULL;
}

/* O desvio escreve 14 bytes: a funcao nao pode terminar antes disso. */
static bool cabe_desvio(const void *f)
{
    const uint8_t *p = (const uint8_t *)f; size_t n = 0;
    while (n < 14) {
        hde64s hs; unsigned t = hde64_disasm(p + n, &hs);
        if (!t || (hs.flags & F_ERROR)) return false;
        if (n + t < 14 && (hs.opcode == 0xC3 || hs.opcode == 0xE9 || hs.opcode == 0xEB)) return false;
        n += t;
    }
    return true;
}

static bool desviar(Detour *d, const char *nome, void *f, void *hook)
{
    if (!f) { lg("%s: nao achei", nome); return false; }
    const uint8_t *b = (const uint8_t *)f; char hx[80]; int k = 0;
    for (int i = 0; i < 24; i++) k += snprintf(hx + k, sizeof(hx) - k, "%02x ", b[i]);
    bool ok = f != (void *)g_open_real && cabe_desvio(f);
    if (ok) { Detour_Construct(d, DetourMode_x64); ok = Detour_DetourFunction(d, (uint64_t)f, hook) != NULL; }
    lg("%s=%p %s %s", nome, f, ok ? "desviada" : "NAO desviada", hx);
    return ok;
}

static void ligar_endereco(void)
{
    if (!ler_server()) { lg("sem server.txt: login continua no endereco original"); return; }
    g_open_real = (open_t)no_libkernel("_open");
    lg("server=%s _open=%p", g_server, (void *)g_open_real);
    if (!g_open_real) { notificar("BFTG Online: nao achei a _open (ver plugin.log)"); return; }
    desviar(&d_kopen, "sceKernelOpen", no_libkernel("sceKernelOpen"), (void *)&kopen_hook);
    if (!desviar(&d_open, "open", no_libkernel("open"), (void *)&open_hook))
        notificar("BFTG Online: open nao desviada (ver plugin.log)");
}

static bool iniciado = false;

static int32_t bftg_start(const char *via)
{
    if (iniciado) return 0;
    iniciado = true;

    OrbisAppInfo ai;
    memset(&ai, 0, sizeof(ai));
    sceKernelGetAppInfo(0, &ai);
    lg("== BFTG-Plus start (via %s) TitleId=%s", via, ai.TitleId);

    ligar_endereco();

    const char *m1 = NULL, *m2 = NULL;
    void *fcheck = resolver_qualquer("sceNpCheckPlus", &m1);
    void *fpoll  = resolver_qualquer("sceNpPollAsync", &m2);
    lg("sceNpCheckPlus=%p (%s)  sceNpPollAsync=%p (%s)",
       fcheck, m1 ? m1 : "-", fpoll, m2 ? m2 : "-");

    if (!fcheck || !fpoll) {
        notificar("BFTG+: nao achei sceNpCheckPlus/PollAsync (ver plugin.log)");
        return 0;
    }

    Detour_Construct(&d_check, DetourMode_x64);
    Detour_Construct(&d_poll,  DetourMode_x64);
    Detour_DetourFunction(&d_check, (uint64_t)fcheck, (void *)&checkplus_hook);
    Detour_DetourFunction(&d_poll,  (uint64_t)fpoll,  (void *)&pollasync_hook);

    lg("hooks de PS Plus instalados");
    notificar("BFTG Online: plugin carregado");
        return 0;
}

int32_t ENTRADA module_start(size_t argc, const void *args) { (void)argc; (void)args; return bftg_start("module_start"); }
int32_t ENTRADA plugin_load(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return bftg_start("plugin_load"); }
int32_t ENTRADA plugin_unload(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return 0; }
int32_t ENTRADA module_stop(size_t argc, const void *args) { (void)argc; (void)args; return 0; }

attr_public const char *g_pluginName = "BFTG-Plus";
attr_public const char *g_pluginDesc = "Power Rangers BFTG - libera PS Plus p/ captura";
attr_public const char *g_pluginAuth = "TotodileZ";
