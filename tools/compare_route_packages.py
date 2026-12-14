"""Compare known client archives locally. Emit counts and fixed feature names only."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

import lz4.block
import UnityPy

from audit_offline_inputs import APP, fingerprints
from check_city_entry import IPA_DIGEST, file_digest

SHOT_IOS = "a43811d552828f2a7643e216be9c243bb31aef3cd3e2a505e46acf8333dc32bf"
SHOT_ANDROID = "3157df721cd7603254840e80472f09fb38eaaf5ce6249a44983007b1cdcb511a"
CLASSES = {"HotFixConfig", "HotFixConfigWrap", "HttpGetAppVersion", "CheckAppVersion",
           "GameConfig", "ConfigData", "WebSocketProxy", "WebSocketManager", "SFSdk"}
MODULES = {"LoginHelper", "LoginDefine", "ServerProxy", "SocketTCP", "WebSocket",
           "SettingsLoginServerRouteView", "SettingsLoginServerRouteItem"}


@contextmanager
def checked(path, expected):
    with path.open("rb") as stream:
        if file_digest(stream) != expected:
            raise ValueError("Unknown archive for this platform or version")
        with ZipFile(stream) as package:
            yield package


def shot_catalog(package):
    """Inspect the outer UnityFS block directory and record names, without executing GLUA."""
    member, = [n for n in package.namelist() if "/luapackage_64_" in n]
    raw = package.read(member)
    start = raw.find(b"UnityFS\0", 1)
    if start != 95 or struct.unpack_from(">Q", raw, start+30)[0] != len(raw)-start:
        raise ValueError("Unexpected UnityFS header")
    packed, original = struct.unpack_from(">II", raw, start+38)
    index = lz4.block.decompress(raw[start+64:start+64+packed], uncompressed_size=original)
    count, = struct.unpack_from(">I", index, 16)
    cursor = start + ((64 + packed + 15) & ~15)
    content = bytearray()
    for i in range(count):
        size, width, flags = struct.unpack_from(">IIH", index, 20 + i*10)
        block = raw[cursor:cursor+width]
        cursor += width
        if (flags & 63) in (2, 3):
            block = lz4.block.decompress(block, uncompressed_size=size)
        elif flags & 63:
            raise ValueError("Unknown compression")
        if len(block) != size:
            raise ValueError("Incomplete block")
        content.extend(block)
    if cursor != len(raw):
        raise ValueError("Incomplete block directory")
    catalog = {}
    for mark in re.finditer(b"GLUA\x01", content):
        pos = mark.start()
        label = re.search(rb"([\w.]+)\0{0,3}$", content[max(0, pos-256):pos-4])
        size, = struct.unpack_from("<I", content, pos-4)
        if label is None or size < 6 or pos+size > len(content):
            raise ValueError("Unknown record layout")
        name = label[1].decode("ascii")
        if name in catalog:
            raise ValueError("Duplicate module name")
        catalog[name] = (size, sha256(memoryview(content)[pos:pos+size]).digest())
    if not catalog:
        raise ValueError("Missing module directory")
    return catalog


# Fixed names distinguish the similarly named transports. No address or account data.
COMPONENTS = {
    "CenturyGame.GameFramework.WebSocketProxy", "UnityWebSocket.WebSocketManager",
    "UnityWebSocket.WebSocket", "com.fpnn.WebSocketClient", "com.fpnn.WebSocketReceiver",
    "com.fpnn.TCPClient", "com.fpnn.rtm.RTMClient", "sfgame.SFSdk", "sfgame.SFSdkMono",
    "sfgame.Android.SFSdkUtilsAndroid", "sfgame.IOS.SFSdkUtilsIOS",
    "CenturyGame_GameFramework_WebSocketProxyWrap", "sfgame_SFSdkWrap",
}


def component_name(script):
    return ".".join(s for s in (script.m_Namespace, script.m_ClassName) if s)


def features(package, catalog, android=False):
    paths = package.namelist()
    if android:
        parts = sorted(n for n in paths if "/globalgamemanagers.assets.split" in n)
        managers = b"".join(package.read(n) for n in parts)
    else:
        managers = package.read(APP + "Data/globalgamemanagers.assets")
    env = UnityPy.load(managers)
    metadata = {obj.path_id: obj.read() for obj in env.objects if obj.type.name == "MonoScript"}
    scripts = {key: obj.m_ClassName for key, obj in metadata.items()}
    component_assemblies = {component_name(obj): obj.m_AssemblyName for obj in metadata.values()
                            if component_name(obj) in COMPONENTS}
    assemblies, = [n for n in paths if n.endswith("/ScriptingAssemblies.json")]
    names = json.loads(package.read(assemblies))["names"]
    sdk = [n for n in paths if n.endswith("/qnsdk_config.json")]
    result = {
        "modules": len(catalog),
        "component_assemblies": component_assemblies,
        "selected_modules": sorted(MODULES & {k.rsplit("_", 1)[-1] for k in catalog}),
        "selected_classes": sorted(CLASSES & set(scripts.values())),
        "websocket_runtime": "UnityWebSocket.Runtime.dll" in names,
        "sdk_config_qne1": any(package.read(n).startswith(b"QNE1") for n in sdk),
        "has_server_txt": any(n.endswith("/server.txt") for n in paths),
    }
    if not android:
        startup = json.loads(package.read(APP + "Data/RuntimeInitializeOnLoads.json"))["root"]
        result["named_initializers"] = sum(
            row.get("className") in {c.rsplit(".", 1)[-1] for c in COMPONENTS} for row in startup)
        attached = set()
        configs = []
        components = references = hotfix_count = null_scripts = 0
        assets = [n for n in paths if n.startswith(APP+"Data/") and re.fullmatch(
            r"(?:resources\.assets|sharedassets\d+\.assets|level\d+)", n.split("/")[-1])]
        for member in assets:
            resources = UnityPy.load(package.read(member))
            for obj in resources.objects:
                if obj.type.name != "MonoBehaviour":
                    continue
                components += 1
                body = obj.get_raw_data()
                if len(body) < 32:
                    continue
                file_id, path_id = struct.unpack_from("<iq", body, 16)
                null_scripts += int((file_id, path_id) == (0, 0))
                externals = obj.assets_file.externals
                if not 1 <= file_id <= len(externals):
                    continue
                if externals[file_id-1].path.split("/")[-1] != "globalgamemanagers.assets":
                    continue
                script = scripts.get(path_id)
                references += int(script is not None)
                if script and component_name(metadata[path_id]) in COMPONENTS:
                    attached.add(component_name(metadata[path_id]))
                if script == "ConfigData":
                    configs.append(body)
                if script == "HotFixConfig":
                    hotfix_count += 1
        result["serialized_scan"] = {
            "files": len(assets), "behaviours": components, "resolved_scripts": references,
            "attached_components": sorted(attached),
            "hotfix_config_instances": hotfix_count, "null_script_refs": null_scripts,
        }
        config, = configs
        result["config_bytes"] = len(config)
        result["config_visible_http_or_ipv4"] = bool(
            re.search(rb"https?://|\b\d{1,3}(?:\.\d{1,3}){3}\b", config, re.I))
    return result


def sdk_summary(package):
    """Count direct calls to a fixed set of SDK interfaces in the known Android APK."""
    from apkutils2.dex.dexparser import DexFile

    dex = DexFile(package.read("classes.dex"), True)
    wrappers = [c for c in dex.classes if c.name.startswith(b"com/unity3d/sdk/")]
    checks = {
        ("SFSdkWrapper", "install", "QNApiFactory", "initApp"): "sdk_init",
        ("SFAccountWrapper", "login", "QNApiFactory", "login"): "sdk_login",
        ("SFAccountWrapper", "sendCallback", "SFSDKUnityCallBack", "onCommonResult"): "account_result",
        ("SFSdkWrapper", "sendCallback", "SFSDKUnityCallBack", "onCommonResult"): "sdk_result",
        ("SFSdkWrapper", "logUserInfoUpdate", "QNApiFactory", "uploadRole"): "role_update",
    }
    found = dict.fromkeys(checks.values(), False)
    methods = ws_calls = 0
    for wrapper in wrappers:
        wrapper.parseData()
        name = wrapper.name.rsplit(b"/", 1)[-1].decode()
        for method in wrapper.data.methods:
            methods += 1
            if not method.code:
                continue
            for op in method.code.bytecode:
                if not (0x6e <= op.opcode <= 0x72 or 0x74 <= op.opcode <= 0x78):
                    continue
                owner, member, _ = dex.method_id(op.args[0]).triple()
                ws_calls += int(b"websocket" in owner.lower() or b"websocket" in member.lower())
                key = (name, method.id.name.decode(), owner.rsplit(b"/", 1)[-1].decode(), member.decode())
                if key in checks:
                    found[checks[key]] = True
    return {"wrapper_classes": len(wrappers), "method_entries": methods,
            "named_websocket_calls": ws_calls, "direct_calls": found}


def compare(ipa, shot, apk=None, inspect_sdk=False):
    with checked(ipa, IPA_DIGEST) as z:
        labels = {}

        def inspect_menu(name, data):
            if name.endswith("_LoginDefine"):
                labels["route_lists"] = all(s in data for s in (b"ServerIPs", b"ServerPorts", b"ServerTags"))
            if name.endswith("_SettingsLoginServerRouteView"):
                labels["menu_metadata"] = all(s in data for s in (b"ReleaseServer", b"tag", b"sort"))

        original = fingerprints(z, "iOS", visit=inspect_menu)
        result = {"kingshot_ios": features(z, original), "kingshot_lua_literals": labels}
    with checked(shot, SHOT_IOS) as z:
        ios = shot_catalog(z)
        result["shotking_ios"] = features(z, ios)
    result["shared_ios_names"] = len(ios.keys() & original.keys())
    if apk is not None:
        with checked(apk, SHOT_ANDROID) as z:
            android = shot_catalog(z)
            result["shotking_android"] = features(z, android, android=True)
            if inspect_sdk:
                result["android_sdk_summary"] = sdk_summary(z)
        common = android.keys() & ios.keys()
        result["shotking_cross_platform"] = {
            "shared_names": len(common),
            "same_record_length": sum(ios[n][0] == android[n][0] for n in common),
            "same_record_sha256": sum(ios[n][1] == android[n][1] for n in common),
        }
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kingshot", type=Path)
    cli.add_argument("shotking", type=Path)
    cli.add_argument("--shotking-apk", type=Path)
    cli.add_argument("--sdk-summary", action="store_true", help="Include Android wrapper counts (apkutils2)")
    args = cli.parse_args()
    if args.sdk_summary and not args.shotking_apk:
        cli.error("--sdk-summary needs --shotking-apk")
    print(json.dumps(compare(args.kingshot, args.shotking, args.shotking_apk, args.sdk_summary), indent=2))
