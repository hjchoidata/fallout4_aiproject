set_xmakever("3.0.0")

includes("lib/commonlibf4")

set_project("FalloutAICompanion")
set_version("0.1.0")
set_license("GPL-3.0")

set_languages("c++23")
set_warnings("allextra")
set_encodings("utf-8")

add_rules("mode.debug", "mode.releasedbg")

target("FalloutAICompanion", function()
    add_rules("commonlibf4.plugin", {
        name = "FalloutAICompanion",
        author = "hjchoidata",
        description = "Local LLM AI companion for Fallout 4"
    })

    add_files("src/**.cpp")
    add_headerfiles("src/**.h")
    add_includedirs("src")
end)
