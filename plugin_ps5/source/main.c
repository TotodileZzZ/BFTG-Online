/*
    main.c - BFTG-PS5 (Power Rangers: Battle for the Grid 1.24 no PS5, sem PSN)

    1) Responde as perguntas que o jogo faz a PSN: "conectado", id de conta, nome,
       disponibilidade, PlayStation Plus e codigo de acesso. Nada sai para a Sony.
    2) Leva o login para o nosso servidor (endereco em /data/GoldHEN/BFTG/server.txt).

    Os programas do jogo chamam o sistema por saltos de 16 bytes:

        ff 25 disp32    jmp [rip+disp]    salta para o endereco guardado no slot
        cc cc cc ...    sobra

    Trocamos o salto (codigo do jogo na memoria), nunca as bibliotecas do sistema. Os
    enderecos sao da versao 1.24; se nao baterem, nada e trocado. Dois dos programas so
    entram depois do jogo abrir, por isso olhamos de novo a cada modulo carregado.

    Entra por plugin_load (nexHEN).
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
#include <orbis/libkernel.h>
#include "../../plugin/source/endereco.h"

int *__error(void);

#define attr_public __attribute__((visibility("default")))
#define ENTRADA attr_public __attribute__((force_align_arg_pointer))
#define BFTG_DIR   "/data/GoldHEN/BFTG"
#define LOGFILE    BFTG_DIR "/plugin.log"
#define SERVER_TXT BFTG_DIR "/server.txt"
#define COPIA      BFTG_DIR "/metadata_trocado.dat"
#define PAGINA     0x4000u

static void lg(const char *fmt, ...)
{
    char m[300]; int k = snprintf(m, sizeof(m), "%7u ", (unsigned)(sceKernelGetProcessTime() / 1000));
    va_list ap; va_start(ap, fmt);
    int n = vsnprintf(m + k, sizeof(m) - k - 1, fmt, ap); va_end(ap);
    if (n < 0) return;
    n += k; if (n > (int)sizeof(m) - 2) n = sizeof(m) - 2;
    m[n] = 0; klog("[BFTG-PS5] %s\n", m); m[n++] = '\n';
    int fd = open(LOGFILE, O_WRONLY | O_CREAT | O_APPEND, 0777);
    if (fd >= 0) { write(fd, m, n); close(fd); }
}
/* registra so as primeiras chamadas de cada funcao */
#define VEZES(q, ...) do { static int v_; if (v_ < (q)) { v_++; lg(__VA_ARGS__); } } while (0)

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

/* ---- usuario do console, nome e numero de conta ---- */
#define NP_ERRO_ARGUMENTO ((int)0x80550003)
#define SEM_USUARIO(u) ((u) < 0)

static uint64_t g_eboot = 0;
static void *do_eboot(uint32_t stub)      /* funcao do sistema que o eboot ja usa */
{
    const uint8_t *s = (const uint8_t *)(g_eboot + stub); int32_t d; memcpy(&d, s + 2, 4);
    return *(void **)(s + 6 + d);
}
#define EB_INITIAL_USER 0x1630070
#define EB_USER_NAME    0x162fe90

static int32_t usuario_inicial(void)
{
    static int32_t u = -1;
    if (u < 0) {
        int32_t x = -1;
        int r = ((int (*)(int32_t *))do_eboot(EB_INITIAL_USER))(&x);
        if (r == 0) u = x; else VEZES(3, "GetInitialUser: 0x%08x", r);
    }
    return u;
}

static void nome_do_usuario(int32_t uid, char out[17])
{
    char t[32]; memset(t, 0, sizeof(t)); memset(out, 0, 17);
    int r = ((int (*)(int32_t, char *, size_t))do_eboot(EB_USER_NAME))(uid, t, 17), k = 0;
    if (r == 0)
        for (int i = 0; t[i] && k < 16; i++) {
            char c = t[i];
            if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_' || c == '-') out[k++] = c;
        }
    if (k < 3) strcpy(out, "PS5Player");
}

/* Sem PSN nao existe numero de conta: sorteamos um por usuario do console e guardamos
   em conta_<usuario>.txt. E por ele que o servidor sabe quem e. */
static bool sortear(uint64_t *v)
{
    int fd = open("/dev/urandom", O_RDONLY, 0); bool ok = false;
    if (fd >= 0) { ok = read(fd, v, sizeof(*v)) == (ssize_t)sizeof(*v); close(fd); }
    if (!ok) *v = sceKernelReadTsc() * 0x9E3779B97F4A7C15ull ^ ((uint64_t)sceKernelGetProcessTime() << 32);
    *v = (*v & 0x0000ffffffffffffull) | 0x7b46000000000000ull;   /* faixa nossa, sempre positiva */
    return ok;
}

static uint64_t conta_do_usuario(int32_t uid)
{
    static struct { int32_t u; uint64_t id; } tab[4]; static int n = 0; static volatile int trava = 0;
    while (__sync_lock_test_and_set(&trava, 1)) sceKernelUsleep(200);
    uint64_t id = 0;
    for (int i = 0; i < n; i++) if (tab[i].u == uid) id = tab[i].id;
    if (!id) {
        char p[96], t[32]; snprintf(p, sizeof(p), BFTG_DIR "/conta_%08x.txt", (unsigned)uid);
        int fd = open(p, O_RDONLY, 0);
        if (fd >= 0) {
            int k = (int)read(fd, t, sizeof(t) - 1); close(fd);
            for (int i = 0; i < k && t[i] >= '0' && t[i] <= '9'; i++) id = id * 10 + (uint64_t)(t[i] - '0');
        }
        if (!id) {
            bool bom = sortear(&id); int k = snprintf(t, sizeof(t), "%llu\n", (unsigned long long)id), g = -1;
            fd = open(p, O_WRONLY | O_CREAT | O_TRUNC, 0777);
            if (fd >= 0) { g = (int)write(fd, t, k); close(fd); }
            lg("conta nova do console (sorteio %s, gravada %s)", bom ? "ok" : "simples", g == k ? "sim" : "NAO");
        }
        if (n < 4) { tab[n].u = uid; tab[n].id = id; n++; }
    }
    __sync_lock_release(&trava);
    return id;
}

/* ---- respostas no lugar da PSN ---- */
static int np_get_state(int32_t uid, int32_t *st)
{
    VEZES(3, "GetState(%d)", uid);
    if (SEM_USUARIO(uid)) return NP_ERRO_ARGUMENTO;
    if (st) *st = 2;                       /* SIGNED_IN */
    return 0;
}
static int np_get_account(int32_t uid, uint64_t *id)
{
    VEZES(4, "GetAccountIdA(%d)", uid);
    if (SEM_USUARIO(uid) || !id) return NP_ERRO_ARGUMENTO;
    *id = conta_do_usuario(uid);
    return 0;
}
static int np_get_online_id(int32_t uid, char *o)          /* 16 letras + fim + 3 */
{
    VEZES(3, "GetOnlineId(%d)", uid);
    if (SEM_USUARIO(uid) || !o) return NP_ERRO_ARGUMENTO;
    char n[17]; nome_do_usuario(uid, n);
    memset(o, 0, 20); memcpy(o, n, strlen(n));
    return 0;
}
static int np_user_by_account(uint64_t id, int32_t *uid)
{
    VEZES(3, "GetUserIdByAccountId"); (void)id;
    int32_t u = usuario_inicial();
    if (!uid || u < 0) return NP_ERRO_ARGUMENTO;
    *uid = u; return 0;
}
static int np_create_req(void)   { static volatile int n = 0x100; int r = __sync_add_and_fetch(&n, 1); VEZES(4, "Create(Async)Request -> %d", r); return r; }
static int np_ok(void)           { return 0; }
static int np_avail(int32_t r, int32_t uid) { VEZES(4, "CheckNpAvailabilityA(%d, %d)", r, uid); return 0; }
static int np_plus(int32_t r, const void *p, uint8_t *res)
{
    (void)p; VEZES(4, "CheckPlus(%d)", r);
    if (res) *res = 1;                     /* authorized */
    return 0;
}
static int np_poll(int32_t r, int32_t *res) { VEZES(4, "PollAsync(%d)", r); if (res) *res = 0; return 0; }
static int np_parental(int32_t r, int32_t uid, int8_t *idade, uint8_t *info)
{
    (void)r; VEZES(3, "GetParentalControlInfoA(%d)", uid);
    if (idade) *idade = 30;
    if (info) memset(info, 0, 3);          /* sem restricao de conteudo, conversa ou criacoes */
    return 0;
}
static int np_restricao(const void *p)     { (void)p; VEZES(2, "SetContentRestriction"); return 0; }
static int np_notify_plus(const void *p)   { (void)p; VEZES(2, "NotifyPlusFeature"); return 0; }
/* o sistema avisaria "desconectado": guardamos o pedido e nunca avisamos nada */
static int np_reg_cb(void *cb, void *ud)   { (void)ud; VEZES(3, "RegisterStateCallback cb=%p", cb); return 0; }
static int np_auth_code(int32_t r, const void *p, char *code, int32_t *issuer)
{
    (void)p; VEZES(3, "AuthGetAuthorizationCodeA(%d)", r);
    if (code) { memset(code, 0, 128); strcpy(code, "BFTG-PS5"); }
    if (issuer) *issuer = 0x100;
    return 0;
}
static int np_id_token(int32_t r, const void *p, char *tok)
{
    (void)p; VEZES(3, "AuthGetIdTokenA(%d)", r);
    if (tok) strcpy(tok, "BFTG-PS5");
    return 0;
}

/* ---- endereco do nosso servidor (mesma troca do plugin do PS4) ---- */
static char g_server[32];
static char g_buf[256 * 1024];
static volatile int g_estado = 0;          /* 0 = ainda nao abriu, 1 = copiando, 2 = pronta, 3 = desistiu */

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
    if (!endereco_valido(p)) return false;
    strncpy(g_server, p, sizeof(g_server) - 1);
    return true;
}

static bool fazer_copia(const char *path)
{
    int in = sceKernelOpen(path, O_RDONLY, 0);
    if (in < 0) { lg("nao abri %s: 0x%08x", path, in); return false; }
    int out = sceKernelOpen(COPIA, O_WRONLY | O_CREAT | O_TRUNC, 0777);
    if (out < 0) { lg("nao criei a copia: 0x%08x", out); sceKernelClose(in); return false; }
    int t = endereco_copiar(g_server, le_fd, &in, grava_fd, &out, g_buf, sizeof(g_buf));
    sceKernelClose(in); sceKernelClose(out);
    lg("%s: %d troca(s) para %s", path, t, g_server);
    return t == 1;
}

static const char *trocar_caminho(const char *path)
{
    static const char alvo[] = "global-metadata.dat"; static int tentativas = 0;
    size_t n = path ? strlen(path) : 0;
    if (!g_server[0] || n < sizeof(alvo) - 1 || strcmp(path + n - (sizeof(alvo) - 1), alvo) != 0) return path;
    /* ha uma copia vazia em Native/Data: se a troca falhar, tentamos na proxima abertura */
    if (__sync_bool_compare_and_swap(&g_estado, 0, 1)) {
        bool ok = fazer_copia(path);
        if (ok) { char m[96]; snprintf(m, sizeof(m), "BFTG Online: servidor %s", g_server); notificar(m); }
        g_estado = ok ? 2 : (++tentativas < 8 ? 0 : 3);
    }
    while (g_estado == 1) sceKernelUsleep(1000);
    return g_estado == 2 ? COPIA : path;
}
static int open_nosso(const char *p, int f, int m)              { return open(trocar_caminho(p), f, m); }
static int kopen_nosso(const char *p, int f, OrbisKernelMode m) { return sceKernelOpen(trocar_caminho(p), f, m); }

/* ---- troca dos saltos ---- */
static int carregar_nosso(const char *nome, size_t a, const void *b, uint32_t c, void *d, void *e);

typedef struct { uint32_t stub; int32_t disp; void *nossa; } Troca;
typedef struct { const char *modulo; const Troca *t; int n; int estado; } Alvo;   /* estado: 0 falta, 1 feito, -1 nao bate */

static const Troca T_EBOOT[] = {
    { 0x162fdb0, 0x40c26a, open_nosso },     { 0x1630de0, 0x40ba52, kopen_nosso },
    { 0x1630280, 0x40c002, carregar_nosso }, { 0x1630060, 0x40c112, np_get_account },
};
static const Troca T_IL2CPP[] = {
    { 0xab8, 0x2e94c32, open_nosso }, { 0xb38, 0x2e94bf2, kopen_nosso }, { 0xbc8, 0x2e94baa, carregar_nosso },
};
static const Troca T_TOOLKIT[] = {
    { 0x2d8, 0xa8922, np_get_state },      { 0x128, 0xa89fa, np_get_account },   { 0x138, 0xa89f2, np_get_online_id },
    { 0x938, 0xa85f2, np_avail },          { 0x948, 0xa85ea, np_plus },          { 0x958, 0xa85e2, np_create_req },
    { 0x968, 0xa85da, np_ok },             { 0x928, 0xa85fa, np_ok },            { 0x828, 0xa867a, np_user_by_account },
    { 0x888, 0xa864a, np_reg_cb },         { 0x898, 0xa8642, np_ok },            { 0x1b8, 0xa89b2, np_create_req },
    { 0x1d8, 0xa89a2, np_auth_code },      { 0x1e8, 0xa899a, np_id_token },      { 0x1c8, 0xa89aa, np_ok },
    { 0x1a8, 0xa89ba, np_ok },
};
static const Troca T_UNITY[] = {
    { 0x1448, 0x1fff4a, np_plus },     { 0x248, 0x20084a, np_create_req },   { 0x258, 0x200842, np_create_req },
    { 0x268, 0x20083a, np_ok },        { 0x278, 0x200832, np_poll },         { 0x1248, 0x20004a, np_get_account },
    { 0x1458, 0x1fff42, np_parental }, { 0x1468, 0x1fff3a, np_notify_plus }, { 0xaa8, 0x20041a, np_restricao },
    { 0x1258, 0x200042, np_user_by_account },
};
#define N(x) (int)(sizeof(x) / sizeof((x)[0]))
static Alvo g_alvos[] = {
    { "eboot.bin", T_EBOOT, N(T_EBOOT), 0 },
    { "Il2CppUserAssemblies.prx", T_IL2CPP, N(T_IL2CPP), 0 },
    { "libSceNpToolkit2.prx", T_TOOLKIT, N(T_TOOLKIT), 0 },
    { "UnityNpToolkit2.prx", T_UNITY, N(T_UNITY), 0 },
};

static bool confere(uint64_t base, const Troca *t)
{
    const uint8_t *s = (const uint8_t *)(base + t->stub); int32_t d; memcpy(&d, s + 2, 4);
    if (s[0] != 0xff || s[1] != 0x25 || d != t->disp) return false;
    for (int i = 6; i < 16; i++) if (s[i] != 0xcc) return false;
    return true;
}

static int trocar_modulo(uint64_t base, const Alvo *a)
{
    for (int i = 0; i < a->n; i++)
        if (!confere(base, &a->t[i])) { lg("%s: 0x%x nao bate com a versao 1.24", a->modulo, a->t[i].stub); return -1; }
    for (int i = 0; i < a->n; i++) {
        uint8_t *s = (uint8_t *)(base + a->t[i].stub);
        uintptr_t p = (uintptr_t)s & ~(uintptr_t)(PAGINA - 1), f = ((uintptr_t)s + 16 + PAGINA - 1) & ~(uintptr_t)(PAGINA - 1);
        int r = sceKernelMprotect((void *)p, f - p, VM_PROT_ALL);
        if (r < 0) { lg("%s: o console nao deixou alterar 0x%x (0x%08x)", a->modulo, a->t[i].stub, r); return -1; }
        uint64_t nossa = (uint64_t)a->t[i].nossa; int32_t zero = 0;
        /* o salto novo so comeca a valer na ultima gravacao: o destino entra antes */
        memcpy(s + 6, &nossa, 8);
        __sync_synchronize();
        __atomic_store_n((int32_t *)(void *)(s + 2), zero, __ATOMIC_SEQ_CST);
    }
    lg("%s: %d de %d ligadas (base %p)", a->modulo, a->n, a->n, (void *)base);
    return 1;
}

static void procurar_modulos(void)
{
    static volatile int trava = 0;
    bool falta = false;
    for (int i = 0; i < N(g_alvos); i++) falta |= g_alvos[i].estado == 0;
    if (!falta) return;
    while (__sync_lock_test_and_set(&trava, 1)) sceKernelUsleep(200);
    OrbisKernelModuleInfoEx info;
    for (int m = 0; m < 1024; m++) {
        memset(&info, 0, sizeof(info)); info.size = sizeof(info);
        if (sceKernelGetModuleInfoInternal(m, &info) < 0) continue;
        for (int i = 0; i < N(g_alvos); i++) {
            if (g_alvos[i].estado != 0 || strcmp(info.name, g_alvos[i].modulo) != 0) continue;
            uint64_t base = (uint64_t)info.segmentInfo[0].address;
            if (i == 0) g_eboot = base;
            g_alvos[i].estado = trocar_modulo(base, &g_alvos[i]);
            if (g_alvos[i].estado < 0) notificar("BFTG Online: jogo diferente da versao 1.24 (ver plugin.log)");
            if (i == 3 && g_alvos[2].estado == 1 && g_alvos[3].estado == 1) notificar("BFTG Online: login sem PSN pronto");
        }
    }
    __sync_lock_release(&trava);
}

static int carregar_nosso(const char *nome, size_t a, const void *b, uint32_t c, void *d, void *e)
{
    int r = (int)sceKernelLoadStartModule(nome, a, b, c, d, e);
    VEZES(40, "modulo %s -> 0x%x", nome ? nome : "?", r);
    procurar_modulos();
    return r;
}

static int32_t bftg_start(const char *via)
{
    static bool iniciado = false;
    if (iniciado) return 0;
    iniciado = true;
    OrbisAppInfo ai; memset(&ai, 0, sizeof(ai));
    sceKernelGetAppInfo(0, &ai);
    lg("== BFTG-PS5 (via %s) TitleId=%s", via, ai.TitleId);
    if (!ler_server()) { lg("sem server.txt valido: nada foi ligado"); notificar("BFTG Online: falta o server.txt"); return 0; }
    procurar_modulos();
    if (g_alvos[0].estado == 1) notificar("BFTG Online: plugin carregado");
    return 0;
}

int32_t ENTRADA module_start(size_t argc, const void *args) { (void)argc; (void)args; return bftg_start("module_start"); }
int32_t ENTRADA plugin_load(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return bftg_start("plugin_load"); }
int32_t ENTRADA plugin_unload(int32_t argc, const char *argv[]) { (void)argc; (void)argv; return 0; }
int32_t ENTRADA module_stop(size_t argc, const void *args) { (void)argc; (void)args; return 0; }

attr_public const char *g_pluginName = "BFTG-PS5";
attr_public const char *g_pluginDesc = "Power Rangers BFTG - online sem PSN no PS5";
attr_public const char *g_pluginAuth = "TotodileZ";
