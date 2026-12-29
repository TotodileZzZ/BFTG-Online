/* Copia o global-metadata.dat trocando o endereco de login da nWay pelo do nosso servidor.
   So muda um texto JSON e mantem o tamanho (completa com espacos). C puro: testado no PC. */
#ifndef ENDERECO_H
#define ENDERECO_H
#include <stddef.h>
#include <string.h>
#include <stdio.h>

#define END_VELHO "\"https://prod.prcon.nwaygames.com:25000/auth/version?market={market}&version={version}\""
#define END_TAM   (sizeof(END_VELHO) - 1)

typedef long (*le_t)(void *ctx, void *buf, size_t n);
typedef long (*grava_t)(void *ctx, const void *buf, size_t n);

static int endereco_valido(const char *h)
{
    size_t n = strlen(h);
    if (n < 1 || n > 24) return 0;
    for (size_t i = 0; i < n; i++) {
        char c = h[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '.' || c == '-')) return 0;
    }
    return 1;
}

/* Devolve quantas trocas fez, ou -1 se a leitura/gravacao falhou. buf precisa de cap > 2*END_TAM. */
static int endereco_copiar(const char *host, le_t le, void *cl, grava_t grava, void *cg, char *buf, size_t cap)
{
    char novo[END_TAM + 64];
    int k = snprintf(novo, sizeof(novo), "\"http://%s:25000/auth/version?market={market}&version={version}\"", host);
    if (k < 0 || (size_t)k > END_TAM) return -1;
    memset(novo + k, ' ', END_TAM - (size_t)k);

    size_t tem = 0; int trocas = 0, fim = 0;
    while (!fim) {
        long r = le(cl, buf + tem, cap - tem);
        if (r < 0) return -1;
        if (r == 0) fim = 1;
        tem += (size_t)r;
        for (size_t i = 0; i + END_TAM <= tem; i++)
            if (buf[i] == '"' && buf[i + 1] == 'h' && memcmp(buf + i, END_VELHO, END_TAM) == 0) {
                memcpy(buf + i, novo, END_TAM); trocas++; i += END_TAM - 1;
            }
        /* guarda o finalzinho: o texto pode estar cortado entre duas leituras */
        size_t fica = fim ? 0 : (tem < END_TAM - 1 ? tem : END_TAM - 1), sai = tem - fica;
        for (size_t p = 0; p < sai;) { long w = grava(cg, buf + p, sai - p); if (w <= 0) return -1; p += (size_t)w; }
        memmove(buf, buf + sai, fica); tem = fica;
    }
    return trocas;
}
#endif
