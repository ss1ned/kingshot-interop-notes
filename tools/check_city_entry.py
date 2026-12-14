"""Report fixed, non-sensitive observations from the user's unmodified iOS 205 IPA."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
from zipfile import ZipFile

from audit_offline_inputs import APP, fingerprints

IPA_DIGEST = "80b8364d4cfaf9e0f6ed1000c382ca56bc0c0a8ba129577d300132eb360a0c25"
CONTROLLERS = {
    "LoginSettingsServerListView": ("SearchServerInfoList", "tonumber", "serverid"),
    "SettingsServerListView": ("SearchServerInfoList", "tonumber", "serverid"),
    "LoginModule": ("OnNetworkInitComp", "TryEnterGame", "IsDataNotInit", "ChangeScene"),
    "MailCtrl": ("EnterGame", "req_mail_type_info", "notify_mail_type_info_syn"),
    "StoreCtrl": ("EnterGame", "ReqShopInfoArray", "req_shop_info_array"),
    "ArenaCtrl": ("EnterGame", "ReqArenaReportRequest", "req_arena_report"),
}


def check(path):
    # Fail closed on other builds. Keep the file open between hashing and reading.
    with path.open("rb") as source:
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
        if digest.hexdigest() != IPA_DIGEST:
            raise ValueError("Expected the checked iOS 1.14.28 (205) archive")
        with ZipFile(source) as ios:
            info = plistlib.loads(ios.read(APP + "Info.plist"))
            counts = dict.fromkeys(("LocalServer", "localhost", "OfflineMode", "CustomServer",
                                    "Standalone", "OfflineGame"), 0)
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
                                            "switchBackToOnlineMode", "Adjust setOfflineMode")}
            return {
                "build": info["CFBundleVersion"],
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
    print(json.dumps(check(parser.parse_args().ipa), indent=2))
