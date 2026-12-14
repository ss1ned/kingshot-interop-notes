"""Report fixed, non-sensitive observations from the user's unmodified iOS 205 IPA."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
from zipfile import ZipFile

from audit_offline_inputs import APP, fingerprints

IPA_DIGEST = "80b8364d4cfaf9e0f6ed1000c382ca56bc0c0a8ba129577d300132eb360a0c25"
DOF_DIGEST = "fcebd3b760b4e66f85a12c2ea7abe6236fe02fdec332d589e5420f5dad808e6c"
CONTROLLERS = {
    "SettingsLoginServerRouteView": ("ReleaseServer", "_InitLoginServerRouteItems",
                                     "GetPriorityLoginServerRouteName"),
    "SettingsLoginServerRouteItem": ("_routeName", "SetCurrentLoginServerRouteName", "RestartGame"),
    "LoginHelper": ("InitServerTab", "GetPriorityLoginServerRouteName", "ServerIp", "ServerPort"),
    "LoginDefine": ("ReleaseServer", "ServerIPs", "ServerPorts"),
    "LoginSettingsServerListView": ("SearchServerInfoList", "tonumber", "serverid"),
    "SettingsServerListView": ("SearchServerInfoList", "tonumber", "serverid"),
    "LoginModule": ("OnNetworkInitComp", "TryEnterGame", "IsDataNotInit", "ChangeScene"),
    "MailCtrl": ("EnterGame", "req_mail_type_info", "notify_mail_type_info_syn"),
    "StoreCtrl": ("EnterGame", "ReqShopInfoArray", "req_shop_info_array"),
    "ArenaCtrl": ("EnterGame", "ReqArenaReportRequest", "req_arena_report"),
}


def file_digest(source):
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1 << 20), b""):
        digest.update(chunk)
    return digest.hexdigest()


def server_file(archive, root):
    """Count configuration lines only. Never expose game URLs or account data."""
    name = root + "Data/Raw/server.txt"
    if name not in archive.namelist():
        return {"present": False, "http_lines": 0, "roles": []}
    roles = []
    for line in archive.read(name).splitlines():
        key, sep, value = line.strip().partition(b"=")
        if sep and key in (b"SERVER", b"AUTH") and value.strip().lower().startswith((b"http://", b"https://")):
            roles.append(key.decode("ascii"))
    return {"present": True, "http_lines": len(roles), "roles": sorted(roles)}


def compare_dof(path):
    with path.open("rb") as source:
        if file_digest(source) != DOF_DIGEST:
            raise ValueError("Expected the checked Dawn of Fire 4.3.0 IPA")
        with ZipFile(source) as archive:
            plist, = (p for p in archive.namelist() if p.startswith("Payload/")
                      and p.count("/") == 2 and p.endswith(".app/Info.plist"))
            root = plist.removesuffix("Info.plist")
            metadata = archive.read(root+"Data/Managed/Metadata/global-metadata.dat")
            return {"version": plistlib.loads(archive.read(plist))["CFBundleShortVersionString"],
                    "server_file": server_file(archive, root),
                    "metadata_server_txt_literals": metadata.lower().count(b"server.txt")}


def check(path):
    # Fail closed on other builds. Keep the file open between hashing and reading.
    with path.open("rb") as source:
        if file_digest(source) != IPA_DIGEST:
            raise ValueError("Expected the checked iOS 1.14.28 (205) archive")
        with ZipFile(source) as ios:
            info = plistlib.loads(ios.read(APP + "Info.plist"))
            platforms = json.loads(ios.read(APP + "ddCommon.json"))["platform"]
            offline_flags = {}
            for target in ("ios", "android"):
                value = platforms[target]["is_offline_games"]
                if type(value) is not bool:
                    raise ValueError("Unexpected SDK flag type")
                offline_flags[target] = value
            counts = dict.fromkeys(("LocalServer", "localhost", "OfflineMode", "CustomServer",
                                    "Standalone", "OfflineGame", "server.txt", "deepLink", "absoluteURL",
                                    "is_offline_games"), 0)
            found = {}

            def inspect(name, body):
                lower = body.lower()
                for term in counts:
                    counts[term] += int(term.lower().encode() in lower)
                key = name.split("_")[-1]
                if key in CONTROLLERS:
                    found[key] = all(word.encode() in body for word in CONTROLLERS[key])

            modules = fingerprints(ios, "iOS", visit=inspect)
            native = {}
            for key, member in (("app", info["CFBundleExecutable"]),
                                ("unity", "Frameworks/UnityFramework.framework/UnityFramework"),
                                ("metadata", "Data/Managed/Metadata/global-metadata.dat")):
                data = ios.read(APP + member)
                native[key] = {word: data.count(word.encode()) + data.count(word.encode("utf-16le"))
                               for word in ("com.apple.configuration.managed", "switchToOfflineMode",
                                            "switchBackToOnlineMode", "Adjust setOfflineMode", "server.txt",
                                            "is_offline_games")}
            return {
                "build": info["CFBundleVersion"],
                "server_file": server_file(ios, APP),
                "sdk_offline_flags": offline_flags,
                "settings_bundle": any(n.startswith(APP+"Settings.bundle/") for n in ios.namelist()),
                "document_types": len(info.get("CFBundleDocumentTypes", [])),
                "url_type_count": len(info.get("CFBundleURLTypes", [])),
                "native_literal_counts": native,
                "recognized_modules": len(modules),
                "lua_module_counts": counts,
                "has_expected_controller_literals": {k: found.get(k, False) for k in CONTROLLERS},
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--dof", type=Path, help="Optional Dawn of Fire 4.3.0 IPA for comparison")
    options = parser.parse_args()
    result = check(options.ipa)
    if options.dof:
        result["dof_reference"] = compare_dof(options.dof)
    print(json.dumps(result, indent=2))
