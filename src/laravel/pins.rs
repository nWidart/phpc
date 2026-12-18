// SHA-256 overrides for audited files differing from Laravel 13.46.0.
// Release v13.48.0, benchmark base 3add6c500f and its optimized revisions
// fc7f156e5c and 45ae7ca5a6. Paths are relative to src/Illuminate.
use super::Revision::{self, *};

pub(super) fn expected(revision: Revision, path: &str) -> Option<&'static str> {
    if revision == Original {
        return None;
    }
    Some(match (path, revision) {
        ("Auth/AuthManager.php", _) => {
            "0312a5424491185be88993a50daae353bcf2c2f8db95c3de527584f258ea7296"
        }
        ("Auth/Middleware/Authenticate.php", _) => {
            "6ea0a30a6720d35d5623fab44f560f59b80c54a23bf632bcf006c4f785850e81"
        }
        ("Auth/SessionGuard.php", _) => {
            "8ea7cae28493f4993bfa1b524d57d1330517084a68eccaf8d23d44c5dd47869a"
        }
        ("Collections/Arr.php", Release) => {
            "2ce78dce4dea4ed004a7407ffa9a59018dda794bbf01741e98cd7c519e57da2e"
        }
        ("Collections/Arr.php", Base | Eight | Ten) => {
            "649de7448a5a330ec4a00ff0bb32216eb9028848e93767fffa4fa20d43f4df65"
        }
        ("Collections/Collection.php", Release | Base) => {
            "7d2539ca617bece47d5d4f57c503c2a7bb928bc5f2bfce64720c2b70d7c8cc58"
        }
        ("Collections/Collection.php", Eight | Ten) => {
            "2393a60b326161d68fe71576550aba26d86a8f69d2182677ff27eded78fad3d7"
        }
        ("Collections/Traits/EnumeratesValues.php", _) => {
            "f8533304e9f5bee32ee752a7e38173455bd04e3b1f9ff23df36f35bff7039a5a"
        }
        ("Container/Container.php", _) => {
            "9f3aa41c66a6597983f043694de2fe879475241c514c002d29f689a0a17fb7ca"
        }
        ("Container/Util.php", Release | Base | Eight) => {
            "cde7d959191347a295f6daf09712441f75ce1f6400f10fc382490027ab805990"
        }
        ("Container/Util.php", Ten) => {
            "e3059c59c70a30245ead07346e41dd2695df30b6a453c8eda4bfcc2e9c92e504"
        }
        ("Cookie/Middleware/EncryptCookies.php", _) => {
            "b0e9a58efd616757aea0f1d3b94b81c2b548eea14db2f8a32d3e9a99bb199c78"
        }
        ("Encryption/Encrypter.php", _) => {
            "d214a77b98ae278b73cd2f58aad3dda6c0f7f1541d7d0390bbffb38b9c968990"
        }
        ("Foundation/Application.php", _) => {
            "50274c83a54f9af56ba2d6618d3cc25374dc88591776977b25fba79f957d05fd"
        }
        ("Foundation/Http/Kernel.php", _) => {
            "b027b3c6e23cb3ec73d5d119c4c92c4b6b774a8ef222c7a8840a449e4f7c00a6"
        }
        ("Foundation/Http/Middleware/PreventRequestForgery.php", _) => {
            "61de67b35763a959338aaf0ae11a08b6e1b6442ff8a527a404a9810154e4a645"
        }
        ("Foundation/Http/Middleware/PreventRequestsDuringMaintenance.php", _) => {
            "2625a4f11283bcdad8456c7b92731ce91ca7f8292216e2f474fc2ef069178db5"
        }
        ("Http/Middleware/HandleCors.php", _) => {
            "548e1a760a18a6bf94648c5366fc8d05508c5e3dc676eb19ea1b8a33241a2475"
        }
        ("Http/Request.php", _) => {
            "8f25a4d6d88670229d07ecffa8ca2ed18a41241026f1bd01122c0e7aee4c8322"
        }
        ("Pipeline/Pipeline.php", Release | Base | Eight) => {
            "8c541ad62f04eb7384f04f966ea9920f7d22618f9772cf58b0036f53fd1b9d39"
        }
        ("Pipeline/Pipeline.php", Ten) => {
            "a00171f10165cc56434886719ff6a6e8d000c5ffd4bcf9833f999875c666732f"
        }
        ("Reflection/Reflector.php", _) => {
            "4f76cf5572d678936fd731faedea425ed05494999743846f4b1f726d7178d96e"
        }
        ("Routing/AbstractRouteCollection.php", _) => {
            "b80e8982030fa07a77a76f7963716f10d3803c7cdc8e5873e245bd3642e8312a"
        }
        ("Routing/CompiledRouteCollection.php", _) => {
            "e842f13c14a03392c30ed227b48d08f9a70f2e9f8c15b97deb92ab766c9ed001"
        }
        ("Routing/MiddlewareNameResolver.php", _) => {
            "87925272aa30d6fe54c9ca539b39bc4c7a1e88ebeeab50aded14b5bba8d42824"
        }
        ("Routing/Pipeline.php", _) => {
            "7e73ee87eeb5584b308fcd6dc2df8ccc2856ffae28330c161c30a660bf6ff3f0"
        }
        ("Routing/ResolvesRouteDependencies.php", _) => {
            "4df4adee4624d1e7fb32776a2ed8f0715a0b27723766851b8cea5728e40e0002"
        }
        ("Routing/Route.php", Release | Base) => {
            "acd70ac014df503dc8d8171d168ec7d1337df17034a403b4ee603f11bb921cac"
        }
        ("Routing/Route.php", Eight | Ten) => {
            "caa5aca9605725784af8e00cc5793d559bd2f28dd7f0d8a1ebd6f4a6aa2e4817"
        }
        ("Routing/RouteCollection.php", _) => {
            "9b9bdf743b79db14f0a2ae2409dcb1063dd463a7f2116c19e6c282c7ee06bfe7"
        }
        ("Routing/Router.php", Release | Base) => {
            "4e1026b17acfaabb368b5a7c40cba1fa8fbcdb80e4d119fe24968d2dc5f5d65f"
        }
        ("Routing/Router.php", Eight | Ten) => {
            "87d1c34a17719079b4805672018c4b7322dd4ea4cd4b0450cd03ab9825d54601"
        }
        ("Routing/SortedMiddleware.php", Release | Base) => {
            "d3f3c3f6429303a4ebeffcfc29893c8afed59ec1d3a9492db865a035ce2342b5"
        }
        ("Routing/SortedMiddleware.php", Eight | Ten) => {
            "493332b5dc9259483b1d8ad1708d43683619f987fd3da81f9ce699e5d5af6c31"
        }
        ("Session/Middleware/StartSession.php", _) => {
            "efb51bef72c03e6f507845b9c89f1544eccdac08062f728a2d76fa5c853ff7cf"
        }
        ("Session/Store.php", Release | Base) => {
            "a6a8e54b7a937265c95030a4900149988dad12ff795088ecb41d715d1b385482"
        }
        ("Session/Store.php", Eight | Ten) => {
            "108d8f98dcf5b473204a6d4fdf98b140021b145914f8de98b6b6381b0c6f1652"
        }
        ("Support/Carbon.php", _) => {
            "ded4b59a597377f5c07f85a07988b8b659a7dc4211aba0c0751d1431a5ee8bf9"
        }
        ("Support/Str.php", _) => {
            "603706a1be4dec8a647927189cdb8da677a722a52c86c1850c071d22d0e82aca"
        }
        _ => return None,
    })
}
