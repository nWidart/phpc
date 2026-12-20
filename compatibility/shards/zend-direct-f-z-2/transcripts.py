"""Check complete transcript evidence for the 20 script-read failures.

Each pinned digest covers one whole transcript from a driver run with
--transcript-digests: exit status, stdout and stderr, bound to the test file
hash and the stage. The driver replaces only the exact ephemeral staging
directory. This check never reads raw output, never parses the first
difference excerpt and never awards credit. A row passes only as an ordinary
strict pass or as the exact reviewed failure. Anything else fails closed.
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "ci"))
from compare import require, validate  # noqa: E402

MANIFEST = HERE / "php-8.4.29.sha256"
STAGES = ("stock", "run", "vm", "embedded")
MODES = STAGES[1:]
# Digests from the offline macOS arm64 run described in the README, in
# STAGES order. Stock exited 0 for all 20 and phpc run matched it.
# 017 and get_resource_id exited 255 in both targets, the rest 0.
PINS = {
    "Zend/tests/008.phpt": (
        "e9afade7f9972a85af29d167453c8ea67580c45a39d101eed7d7c095360a263d",
        "1b5b72e17b0efe8aae1ae6f488b2042e2b9a26bdf7cea7debd4dae6334fcae2d",
        "3c76f87ead5127b6cb8683fae3097b297e997b1508f6c657c04a7dce9938d4f9",
        "3ef7dcb195e2b3b9a3aeddd220cd115dd17550a85fdae81b711eb3a54bc16a7d",
    ),
    "Zend/tests/017.phpt": (
        "ba87d639964ababcc5cc24d593bc03dfa5019e368535479c3928e5c387ef0b9e",
        "e983510535329cf71650a325c17637221ae281f9cb1059a5a16209a19ce828c1",
        "b7a2598d498c8819c8a70738cffab40510d028116c77efc20e7e1df77714cac5",
        "b16ee20ee6aead9d29b1b369de49a979a9c92f5e2ac2bd39aada0459ce3627a6",
    ),
    "Zend/tests/019.phpt": (
        "744a7b9e9ac89fff7dcfef2d1c4b0f6b57cf806cbb431f0abd866a0e5ad0d5cc",
        "a9428fe9c39511ca64abd08e99d80c4632f4678a1aaf4022817e362512cda0da",
        "f7a78891295238646d9a940fc6c7ec68a42a083a259f9029f1dccc28f29a6058",
        "711f2c0b032a380df318f60727a353bff001fb6f53c37bc372f3df2bb0f24699",
    ),
    "Zend/tests/gc_034.phpt": (
        "3ebfd4c5970e0a2c480d0de27bdd6fda34c1e7b6d82878fb1bc0b076939392b4",
        "063af55d73abaf9f7602895e1c0dba2635810fa5d01634b10b9479e92c8dbde4",
        "c5ed0790d7213f1c90e5f42975a1f5cad63fbea27477bd0087e854ef9e96e434",
        "0d5a47d3a09bd7806f4b74bb6ff7bcc419525e50c116aac35e65b8d55fa369bf",
    ),
    "Zend/tests/get_resource_id.phpt": (
        "95cbfa529676b9920900a82a7e4dbb9fc6695930024c95032d76c8e3cc6d5840",
        "e581cb945eee4216240cd580e42eb84ee5a43b52b39b173c4ef5186fe497f4be",
        "e2abad05f250a794a228aab9539708d1d6ce36df69963674785174e3d2daa661",
        "484676b6345ae277042f705aaeeee1945f2b32d7ee6285223efabc16a7844a9b",
    ),
    "Zend/tests/isset_str_offset.phpt": (
        "e4105cf82d0a15bcb849705214ea3179b3281df89babe84ad036bd0e9a90cd37",
        "012b0aa9cc7c5cb7896d086d6ea2ad0a574766b9c2a766eb562d4433e8552214",
        "bbe29a0c5cb73ec2f4ef0cb84e2e7fcc3f808143162528dcdaa08bcdd5eb4186",
        "56b9f6450bb0505771dbb6883b69a86cd5af7dab4513618f910c82dd0d7e3594",
    ),
    "Zend/tests/offset_array.phpt": (
        "3df1a3c0baf585b1bbe4d360cb212404d50f45715b7a87eed4ba1b95c18e8d9d",
        "020ea868f6af4548ac43b72004b994dfceb479a409bd8608901dd81e212ba1a1",
        "9dfe0f20f6cbcbddcce2b1084d44f0ab1228532d97d53a11755711cc7720f7ff",
        "6de3e779df7fc5f8188a945f84adc2d2dcfe56894a9739fa23b42162ab467223",
    ),
    "Zend/tests/offset_bool.phpt": (
        "83a1503adc12f82ad805ca629d82504ca88e1301d41cbb267167a74745904b7e",
        "d3bb3b9fcc2f4c8a05d6973835c1fb3b6e2dcd0eefa1fd3e47378e4e3a96b09b",
        "b4364cae407172458c24347371c900927fcd1c71e4bb4d32b4684aeb27a8f72f",
        "fb2919defde6904dcc67cee2fc1bb1b38912c9b3954e2bb8916df9b31452d3ba",
    ),
    "Zend/tests/offset_long.phpt": (
        "726ec7215218798a52039f883f54484334d331a6db35e1003a7ac543941ff3ca",
        "b4a7d456ee4e1bb7e322a2e436779fbddb1410c51362987af99b9fbe437c6b97",
        "f30345f44d728444cdc879f1ca9282b45f233555d464d668fc81b6f5e96dba45",
        "4507584e7cc83dc2bc27ebcbd76ba6387390216985eed7d7b4c51397df570811",
    ),
    "Zend/tests/offset_null.phpt": (
        "a0152a1eea9d2364a3ddb73eb09564b34d8f215a7aab58e6fb4c18ac9686a3af",
        "c63e09901e6be5dd78ac565322a76ff95e6796d18a101033850ad3f86b8d6604",
        "43d25e222225e32047d7b4230afa7e69646921145e9f9a5862c51bb5b5008c0e",
        "0191db5d07af8d2241d4839b7b8d924bc3b957101828693902fc1a3fed095b2b",
    ),
    "Zend/tests/offset_string.phpt": (
        "2333e7eb37c237466af1806e0211a259585f70d422a8502ea2d909b4c3ef3086",
        "38a939b393c8282f2edfba7d1b3b66c33193a4162cafdbafb5b75a649d6d93d2",
        "b5c1ada592e27579bdceebb172147930b4e0dc9ebc0aaba7f566b0bbf5e4b288",
        "30778b6c5306c8b20e3bf156c7c35153e2ad9c08f1beb0db80d62bae6f71d37b",
    ),
    "Zend/tests/resource_key.phpt": (
        "97bbd6a2034a7bc85383bca540f7ce092df8360cd133a386568704929fe9d10d",
        "59e9303a2e5c19576cd2291a0b307b29d22d649fd19b8db2908a904a86d5e037",
        "79a39ea44c94723cb13c2bf7a6637974c7dfd71ffcf223ef02cd64e20d2031d1",
        "232c52d79b7d4ee1191d956fdc1b51ac1380261c8d8b445b01e832c47d9f9e02",
    ),
    "Zend/tests/settype_array.phpt": (
        "5ee1ea75e31a1f3bee3d6d8e19079597bd4b7095820a0a4063339c6ed4be69ab",
        "1d86426057b8d7f09959e7913211094b609362601ea80cec4b4d6ab32660e05c",
        "37114ade5552fa45893c26d5194658f0a6097e4b774e170002d57e3d31a1168e",
        "310e7b29509e5514c7e2c9ded0e6f3eef41eb42651320db1f3ccc108f729dbfd",
    ),
    "Zend/tests/settype_bool.phpt": (
        "2ad94e5d258c46e4983b4015ed37315005c2514172fe1ad87ff5cb0d3d952c1c",
        "711dd98a381e3e79e57011effd9b2c5d14046b5f5bb5a9a32ea63a2ba1777c97",
        "c99b0a4dbcb2dfbf79f78630add44906fabaa7ad26872ca6eb8cc672dab8351a",
        "4c7444759a73b7f39d86444ab688d679bd56a7c81c22c3cf711a1816cc089dfc",
    ),
    "Zend/tests/settype_double.phpt": (
        "39b8a5ad667ae4d746c40d21901f05d6ce181443d606d651a7bf8b1f7cd96bc9",
        "34b75cc1af9820b93476843c8212b84de0cf625cc54c0a952651018929456e9f",
        "2e5485d689a425a5a8b756e16bc0e6310694ea719c719876cb15736209085bdd",
        "ef48d4a44f9026c9f7dd9bbc4eac87dec1c8f8e14b4a2a4388b6152f1776289a",
    ),
    "Zend/tests/settype_int.phpt": (
        "7f365ad4b254d79697ab42b6f038be87b77de3ddfc942a6a16084a4dd4cd9354",
        "60ab0c0f018d0f8b9708041049e681c74d0d8b31a77b515ec30d38c5e8176fc8",
        "1c6fd3fabcfeb286cc2f8f9561e559966ff0daa33e2cbd48ac7c7909273f88c4",
        "8f12cd49ae3cf4488b1ab6ec4d133949a42c1cf294e4e742660c08ca189bfa58",
    ),
    "Zend/tests/settype_null.phpt": (
        "b445a14dc82dcfcd7723f379efc9efd43946decd33904cf040addc21d3297044",
        "47324691ed6d52ce9f9701b003549a3cf2e3a63138bca377168ec448a3079124",
        "ed2fd32add42d5c9924f1ad4bb4f94569bd5e83b04cd20dbe70381c78bf5c37d",
        "2482aa6209f52e6fef92423092bb15ca7a74da23eb136d3fcab4d0f24f846dec",
    ),
    "Zend/tests/settype_object.phpt": (
        "9dd8f2d77e1e09f4d640d126aeace0588a1faaf936ba71482490d29ee94e0e72",
        "2679229dc1d66dcaad6bbb10dc3fbe05509579c80fca388e60773cea4f26f533",
        "077ec61a8633f3bc9332738835bfededebc15aa85a121e5816d490ef72c61280",
        "7087e4c0b111c49a87e73b849f611be9fed3872b29ee761bfdabe91d5a6454fe",
    ),
    "Zend/tests/settype_resource.phpt": (
        "93948265b8107407f24ae043b9c3063aceb1412d2826becf8081b0b41d6f1956",
        "12e5f5876ebaac7773b081b2386b236f115a1935d952b5a12e63d0c57127b656",
        "2d72c9e3a3666a6e0d47019d3a8dccb7bd0c09c332e5aaa9942fca9d446ab89b",
        "347b892a23938578d81877b6b3f1da3ae6657915efadf75555b7f0401cd63547",
    ),
    "Zend/tests/settype_string.phpt": (
        "ceccfd4b83392a4d5cb871afdfb9f7ef39d980f5a5084c7f0e0de90d3cb48c07",
        "f0a6500fa457363db9ededb38f6e07bfcaa5c2edf3a81c80ef780543f6cd7ba8",
        "70bcbce5932692f0291375acafd5c92b867acd26993543664a3425974c1401bc",
        "88acffb18569f88e1cf591bc528e0689c54eb03d8b37cb975be6874744825525",
    ),
}


def manifest():
    rows = (line.split("  ", 1) for line in MANIFEST.read_text().splitlines())
    return {name: digest for digest, name in rows}


def check(report, pins=PINS):
    """Classify each pinned row as "pass" or "reviewed_failure", or raise."""
    rows = validate(report)
    require(report.get("transcript_digests") is True, "missing transcript digests")
    require(report.get("baseline") == "sdk" and not report["local"] and not report["files"]
            and set(report["modes"]) == set(MODES) and not report["auto_extensions"],
            "not a relocatable SDK run in all three modes")
    sources = manifest()
    require(set(pins) <= rows.keys() <= sources.keys(), "report does not cover the pinned paths")
    outcomes = {}
    for name, digests in pins.items():
        row = rows[name]
        require(row["sha256"] == sources[name], f"{name}: test hash differs from the manifest")
        modes = tuple(row.get(mode) for mode in MODES)
        observed = row.get("transcripts", {})
        if row["status"] == "PASS":
            # A genuine fix keeps its ordinary strict pass. The driver proved
            # the match; a digest cannot, because targets print /__phpc__
            # where stock prints the staging path. A digest can only expose a
            # contradiction: a passing target that still printed the pinned
            # failure transcript.
            require(modes == ("PASS",) * 3 and row["verdict"] == "PASS", f"{name}: inconsistent pass")
            require(set(observed) == set(STAGES), f"{name}: incomplete transcript evidence")
            for stage, pinned in zip(STAGES[2:], digests[2:]):
                require(observed[stage] != pinned, f"{name}: {stage} passed with the reviewed failure transcript")
            outcomes[name] = "pass"
            continue
        require((row.get("stock_exit"), *modes, row["verdict"]) == (0, "PASS", "FAIL", "FAIL", "FAIL")
                and "pack_diagnostic" not in row and "xfail" not in row,
                f"{name}: unexpected modes or verdict")
        require(set(observed) == set(STAGES), f"{name}: incomplete transcript evidence")
        # Check every stage on its own. Equal targets do not stand in for each other.
        for stage, expected in zip(STAGES, digests):
            require(observed[stage] == expected, f"{name}: {stage} transcript differs from the reviewed one")
        outcomes[name] = "reviewed_failure"
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="private driver report with transcript digests")
    options = parser.parse_args()
    try:
        outcomes = check(json.loads(options.report.read_bytes()))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"invalid transcript evidence: {exc}")
    for name, outcome in outcomes.items():
        print(name, outcome)
    print("cases", len(outcomes), {kind: list(outcomes.values()).count(kind)
                                     for kind in ("pass", "reviewed_failure")})


if __name__ == "__main__":
    main()
