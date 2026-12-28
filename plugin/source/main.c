/*
    main.c - BFTG-Plus (Power Rangers: Battle for the Grid, PS4)

    Libera a checagem de PlayStation Plus DENTRO do processo do jogo, para a conta
    (PSN real, sem Plus) conseguir entrar no matchmaking online e a gente poder
    CAPTURAR o protocolo da nWay antes do servidor fechar (31/12/2026).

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
#include <unistd.h>
#include <GoldHEN/Common.h>
#include <GoldHEN/Utilities.h>
#include <GoldHEN/Detour.h>
#include <orbis/libkernel.h>

#define attr_public __attribute__((visibility("default")))
/* GoldHEN do PS4 entra com a pilha 8 bytes fora do alinhamento de 16; sem isto o
   compilador usa movaps e derruba o jogo. */
#define ENTRADA attr_public __attribute__((force_align_arg_pointer))

#define BFTG_DIR "/data/GoldHEN/BFTG"
#define LOGFILE  BFTG_DIR "/plugin.log"

static void lg(const char *fmt, ...)
{
    char m[256];
    va_list ap; va_start(ap, fmt);
    vsnprintf(m, sizeof(m), fmt, ap); va_end(ap);
    klog("[BFTG-Plus] %s\n", m);
    int fd = open(LOGFILE, O_WRONLY | O_CREAT | O_APPEND, 0777);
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

static bool iniciado = false;

static int32_t bftg_start(const char *via)
{
    if (iniciado) return 0;
    iniciado = true;

    OrbisAppInfo ai;
    memset(&ai, 0, sizeof(ai));
    sceKernelGetAppInfo(0, &ai);
    lg("== BFTG-Plus start (via %s) TitleId=%s", via, ai.TitleId);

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
    notificar("BFTG+: PS Plus liberado (captura)");
    return 0;
}

int32_t ENTRADA module_start(size_t argc, const void *args) { (void)argc; (void)args; return bftg_start("module_start"); }
int32_t ENTRADA plugin_load(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return bftg_start("plugin_load"); }
int32_t ENTRADA plugin_unload(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return 0; }
int32_t ENTRADA module_stop(size_t argc, const void *args) { (void)argc; (void)args; return 0; }

attr_public const char *g_pluginName = "BFTG-Plus";
attr_public const char *g_pluginDesc = "Power Rangers BFTG - libera PS Plus p/ captura";
attr_public const char *g_pluginAuth = "TotodileZ";
