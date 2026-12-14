#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Restaure source/jellyfin/JellyfinClient.cpp depuis l'upstream (base saine),
puis y applique le support des serveurs Emby (préfixe /emby, découverte UDP,
URL de lecture).

Le contrôle d'équilibre des accolades est informatif (jamais bloquant) :
le vrai contrôle, c'est la compilation qui suit.
Usage : python3 patches/fix_emby.py
"""

import re
import sys
import urllib.request

SRC = "source/jellyfin/JellyfinClient.cpp"
UPSTREAM_CANDIDATES = (
    "https://raw.githubusercontent.com/fabienmillet/WiiFin/main/"
    "source/jellyfin/JellyfinClient.cpp",
    "https://raw.githubusercontent.com/fabienmillet/WiiFin/master/"
    "source/jellyfin/JellyfinClient.cpp",
)
MARK = "static std::map<std::string, JellyfinServerInfo> s_serverInfo;"

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "WiiFin-Emby-fix/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")

def save(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

# --- Transformations (ancres exactes du fichier upstream) -------------------

HELPERS = (
    '/* Serveur détecté : Emby sert son API sous /emby, Jellyfin à la racine. */\n'
    'struct JellyfinServerInfo {\n'
    '    std::string prefix;   /* "" = Jellyfin, "/emby" = Emby */\n'
    '    bool emby = false;\n'
    '};\n'
    '\n'
    '/* Cache du préfixe API par serveur (clé = scheme://host:port) */\n'
    'static std::map<std::string, JellyfinServerInfo> s_serverInfo;\n'
    '\n'
    'static std::string serverKey(bool tls, const std::string& host, int port) {\n'
    '    return std::string(tls ? "https://" : "http://") + host +\n'
    '           ":" + std::to_string(port);\n'
    '}\n'
    '\n'
    'static JellyfinServerInfo cachedServerInfo(const std::string& host, int port, bool tls) {\n'
    '    auto it = s_serverInfo.find(serverKey(tls, host, port));\n'
    '    return it == s_serverInfo.end() ? JellyfinServerInfo() : it->second;\n'
    '}\n')

ANCHOR = "#include <ogcsys.h>\n\n// ---------------------------------------------------------------------------\n// mbedTLS BIO callbacks"

UDP_OLD = (
    r'    const char\* msg = "Who is JellyfinServer\?";\n'
    r'    auto sendBroadcast = $$&$$$int round$ \{\n'
    r'        s32 a = net_sendto$sock, msg, \(s32$strlen$msg$, 0,\n'
    r'                           $struct sockaddr\*$&dest255, IOS_ADDR_LEN\);\n'
    r'        s32 b = haveSubnet \? net_sendto$sock, msg, \(s32$strlen$msg$, 0,\n'
    r'                                        $struct sockaddr\*$&destSubnet, IOS_ADDR_LEN\)\n'
    r'                           : 0;\n'
    r'        SYS_Report$"$$Discover$$ question %d: to all %d, to the subnet %d\\n", round, \(int$a, $int$b\);\n'
    r'    };')

UDP_NEW = (
    '    static const char* QUESTIONS[] = { "Who is JellyfinServer?", "Who is EmbyServer?" };\n'
    '    auto sendBroadcast = [&](int round) {\n'
    '        for (const char* msg : QUESTIONS) {\n'
    '            s32 a = net_sendto(sock, msg, (s32)strlen(msg), 0,\n'
    '                               (struct sockaddr*)&dest255, IOS_ADDR_LEN);\n'
    '            s32 b = haveSubnet ? net_sendto(sock, msg, (s32)strlen(msg), 0,\n'
    '                                            (struct sockaddr*)&destSubnet, IOS_ADDR_LEN)\n'
    '                               : 0;\n'
    '            SYS_Report("[Discover] \'%s\' question %d: to all %d, to the subnet %d\\n",\n'
    '                       msg, round, (int)a, (int)b);\n'
    '        }\n'
    '    };')

HTTP_OLD = (
    r'    if $!parseUrl\(url, host, port, basePath, isHttps$\) return -1;\n'
    r'    return request$isHttps, host, port, basePath, method, contentType, body,\n'
    r'                   authToken, responseBody, maxResponse$;')

HTTP_NEW = (
    '    if (!parseUrl(url, host, port, basePath, isHttps)) return -1;\n'
    '\n'
    '    /* Emby sert son API sous /emby : détecte le préfixe une fois par\n'
    '     * serveur (cache) avant la première requête. */\n'
    '    {\n'
    '        const std::string key = serverKey(isHttps, host, port);\n'
    '        if (s_serverInfo.find(key) == s_serverInfo.end()) {\n'
    '            JellyfinServerInfo info;\n'
    '            std::string body;\n'
    '            /* Probe d\'abord sur le chemin saisi par l\'utilisateur. */\n'
    '            std::string probe = (basePath == "/")\n'
    '                ? "/System/Info/Public"\n'
    '                : basePath + "/System/Info/Public";\n'
    '            int st = request(isHttps, host, port, probe, "GET", "", "", "",\n'
    '                             body, 4096);\n'
    '            if (st == 200) {\n'
    '                info.emby = jsonGetString(body, "ProductName").find("Emby") !=\n'
    '                            std::string::npos;\n'
    '            } else if (basePath == "/") {\n'
    '                /* Racine sans réponse : Emby sert tout sous /emby */\n'
    '                st = request(isHttps, host, port, "/emby/System/Info/Public",\n'
    '                             "GET", "", "", "", body, 4096);\n'
    '                if (st == 200) {\n'
    '                    info.prefix = "/emby";\n'
    '                    info.emby = jsonGetString(body, "ProductName").find("Emby") !=\n'
    '                                std::string::npos;\n'
    '                }\n'
    '            }\n'
    '            s_serverInfo[key] = info;\n'
    '        }\n'
    '        const std::string& prefix = s_serverInfo[key].prefix;\n'
    '        if (!prefix.empty() &&\n'
    '            basePath.compare(0, prefix.size(), prefix) != 0)\n'
    '            basePath = prefix + basePath;\n'
    '    }\n'
    '\n'
    '    return request(isHttps, host, port, basePath, method, contentType, body,\n'
    '                   authToken, responseBody, maxResponse);')

DIRECT_OLD = (
    '    out.url = addScheme(serverUrl) + "/Videos/" + itemId + "/stream?static=true&MediaSourceId=" +\n'
    '              mediaSourceId + "&DeviceId=" + s_deviceId + "&PlaySessionId=" + out.playSessionId +\n'
    '              "&ApiKey=" + auth.accessToken;')

DIRECT_NEW = (
    '    std::string prefix = "";\n'
    '    {\n'
    '        std::string h, bp; int p; bool t;\n'
    '        if (parseUrl(serverUrl, h, p, bp, t)) prefix = cachedServerInfo(h, p, t).prefix;\n'
    '    }\n'
    '    out.url = addScheme(serverUrl) + prefix + "/Videos/" + itemId +\n'
    '              "/stream?static=true&MediaSourceId=" + mediaSourceId +\n'
    '              "&DeviceId=" + s_deviceId + "&PlaySessionId=" + out.playSessionId +\n'
    '              "&ApiKey=" + auth.accessToken;')

TRANSCODE_OLD = '    outUrl = addScheme(serverUrl) + relUrl;'

TRANSCODE_NEW = (
    '    /* La TranscodingUrl de Jellyfin est relative (commence par \'/\') ; chez\n'
    '     * certaines versions d\'Emby elle peut être absolue. */\n'
    '    if (relUrl.compare(0, 7, "http://") == 0 ||\n'
    '        relUrl.compare(0, 8, "https://") == 0) {\n'
    '        outUrl = relUrl;\n'
    '    } else {\n'
    '        std::string prefix = "";\n'
    '        {\n'
    '            std::string h, bp; int p; bool t;\n'
    '            if (parseUrl(serverUrl, h, p, bp, t)) prefix = cachedServerInfo(h, p, t).prefix;\n'
    '        }\n'
    '        outUrl = addScheme(serverUrl) + prefix + relUrl;\n'
    '    }')

AUDIO_OLD = (
    '    char audioUrl[1024];\n'
    '    std::string schemedSvr = addScheme(serverUrl);\n'
    '    if (direct)\n'
    '        snprintf(audioUrl, sizeof(audioUrl),\n'
    '            "%s/Audio/%s/stream?static=true&MediaSourceId=%s&DeviceId=%s&PlaySessionId=%s&ApiKey=%s",\n'
    '            schemedSvr.c_str(), itemId.c_str(), itemId.c_str(), s_deviceId.c_str(),\n'
    '            outPlaySessionId.c_str(), auth.accessToken.c_str());\n'
    '    else\n'
    '        snprintf(audioUrl, sizeof(audioUrl),\n'
    '            "%s/Audio/%s/stream.mp3?MediaSourceId=%s&DeviceId=%s&PlaySessionId=%s"\n'
    '            "&AudioCodec=mp3&AudioBitRate=320000&MaxAudioChannels=2&StartTimeTicks=%lld"\n'
    '            "&TranscodeReasons=%s&ApiKey=%s",\n'
    '            schemedSvr.c_str(), itemId.c_str(), itemId.c_str(), s_deviceId.c_str(),\n'
    '            outPlaySessionId.c_str(), (long long)startTimeTicks, why.c_str(), auth.accessToken.c_str());')

AUDIO_NEW = (
    '    char audioUrl[1024];\n'
    '    std::string schemedSvr = addScheme(serverUrl);\n'
    '    std::string prefix = "";\n'
    '    {\n'
    '        std::string h, bp; int p; bool t;\n'
    '        if (parseUrl(serverUrl, h, p, bp, t)) prefix = cachedServerInfo(h, p, t).prefix;\n'
    '    }\n'
    '    if (direct)\n'
    '        snprintf(audioUrl, sizeof(audioUrl),\n'
    '            "%s%s/Audio/%s/stream?static=true&MediaSourceId=%s&DeviceId=%s&PlaySessionId=%s&ApiKey=%s",\n'
    '            schemedSvr.c_str(), prefix.c_str(), itemId.c_str(), itemId.c_str(),\n'
    '            s_deviceId.c_str(), outPlaySessionId.c_str(), auth.accessToken.c_str());\n'
    '    else\n'
    '        snprintf(audioUrl, sizeof(audioUrl),\n'
    '            "%s%s/Audio/%s/stream.mp3?MediaSourceId=%s&DeviceId=%s&PlaySessionId=%s"\n'
    '            "&AudioCodec=mp3&AudioBitRate=320000&MaxAudioChannels=2&StartTimeTicks=%lld"\n'
    '            "&TranscodeReasons=%s&ApiKey=%s",\n'
    '            schemedSvr.c_str(), prefix.c_str(), itemId.c_str(), itemId.c_str(),\n'
    '            s_deviceId.c_str(), outPlaySessionId.c_str(), (long long)startTimeTicks,\n'
    '            why.c_str(), auth.accessToken.c_str());')

GUARDS = [
    ("if (linkMeasuredFor == serverUrl) return;", True,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) return;\n'
     '    }\n'),
    ("out = TrickplayInfo{};", True,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) return false;\n'
     '    }\n'),
    ("    char path[160];", False,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) { outBytes.clear(); return false; }\n'
     '    }\n'),
    ("out = IntroInfo{};", True,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) return true;\n'
     '    }\n'),
    ('std::string url = serverUrl + "/QuickConnect/Initiate";', False,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) {\n'
     '            errMsg = N_("QuickConnect is not available on Emby"); return false;\n'
     '        }\n    }\n'),
    ('std::string url = serverUrl + "/QuickConnect/Connect?Secret=" + secret;', False,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) return false;\n'
     '    }\n'),
    ('std::string url  = serverUrl + "/Users/AuthenticateWithQuickConnect";', False,
     '    {\n        std::string h, bp; int p; bool t;\n'
     '        if (parseUrl(serverUrl, h, p, bp, t) && cachedServerInfo(h, p, t).emby) {\n'
     '            errMsg = N_("QuickConnect is not available on Emby"); return false;\n'
     '        }\n    }\n'),
]

def main():
    # 1. Base saine : télécharge l'original upstream (main, puis master)
    src = None
    last_err = ""
    for url in UPSTREAM_CANDIDATES:
        try:
            print("[Emby] Téléchargement depuis : %s" % url.split("/")[4:6])
            src = fetch(url)
            break
        except Exception as e:
            last_err = str(e)
            continue
    if src is None:
        print("::error::Impossible de télécharger l'upstream : %s" % last_err)
        sys.exit(1)

    # Sanité du contenu (pas un 404 HTML)
    if "JellyfinClient" not in src or "#include" not in src:
        print("::error::Le contenu téléchargé ne ressemble pas à JellyfinClient.cpp.")
        sys.exit(1)

    save(SRC, src)
    print("[Emby] OK : fichier restauré depuis l'upstream.")

    if MARK in src:
        print("[Emby] Déjà transformé (marqueur présent) — rien à faire.")
        sys.exit(0)

    # 2. Helpers après #include <ogcsys.h>
    if src.count(ANCHOR) != 1:
        print("::error::Ancrage 'ogcsys' introuvable.")
        sys.exit(1)
    src = src.replace(ANCHOR, "#include <ogcsys.h>\n\n" + HELPERS + "// ---------------------------------------------------------------------------\n// mbedTLS BIO callbacks", 1)

    # 3. Découverte UDP
    src, n = re.subn(UDP_OLD, UDP_NEW, src, count=1)
    if n != 1:
        print("::error::Bloc découverte UDP introuvable.")
        sys.exit(1)

    # 4. httpRequest : préfixe /emby
    src, n = re.subn(HTTP_OLD, HTTP_NEW, src, count=1)
    if n != 1:
        print("::error::Fin de httpRequest() introuvable.")
        sys.exit(1)

    # 5. URL direct play, transcode, audio
    for old, new, label in [
        (DIRECT_OLD, DIRECT_NEW, "URL direct play"),
        (TRANSCODE_OLD, TRANSCODE_NEW, "URL transcode"),
        (AUDIO_OLD, AUDIO_NEW, "URL audio"),
    ]:
        if old not in src:
            print("::error::%s introuvable." % label)
            sys.exit(1)
        src = src.replace(old, new, 1)

    # 6. Gardes optionnelles (ne bloquent pas si absentes)
    for token, after, snippet in GUARDS:
        if token not in src:
            print("[Emby] AVERTISSEMENT (ignoré) : garde introuvable -> " + token[:50])
            continue
        idx = src.index(token) + (len(token) if after else 0)
        src = src[:idx] + "\n" + snippet + src[idx:]
        print("[Emby] OK (optionnel) : garde -> " + token[:50])

    # 7. Écriture (la compilation validera)
    save(SRC, src)
    print("[Emby] Terminé : %s mis à jour (support Emby)." % SRC)
    print("[Emby] Résumé : découverte UDP + préfixe /emby + URL directe/transcode/audio + gardes.")
    print("[Emby] Prochaine étape : la compilation valide le C++.")

if __name__ == "__main__":
    main()