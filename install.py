"""Legacy CLI package entry point; shares the supported packaging implementation."""
from tools.package_project import main


if __name__ == "__main__":
    main("cli", legacy=True)
