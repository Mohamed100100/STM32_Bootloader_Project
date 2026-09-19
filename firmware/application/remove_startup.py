Import("env")

# Remove default startup from compilation
env.Replace(
    CPPDEFINES=[
        d for d in env.get("CPPDEFINES", [])
    ]
)

def filter_startup(node):
    path = str(node.get_path())
    # Remove framework startup
    if "startup_stm32f401" in path.lower() and "src" not in path:
        print(f"Filtering out: {path}")
        return None
    return node

env.AddBuildMiddleware(filter_startup)