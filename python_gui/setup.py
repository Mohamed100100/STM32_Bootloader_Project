from setuptools import setup, find_packages

setup(
    name="stm32-bootloader-gui",
    version="1.0.0",
    description="STM32 Bootloader Flash Tool",
    author="Your Name",
    author_email="your.email@example.com",
    packages=find_packages(),
    install_requires=[
        "PyQt5>=5.15.0",
        "pyserial>=3.5",
        "pyelftools>=0.29",
    ],
    entry_points={
        "console_scripts": [
            "stm32-flasher=main:main",
        ],
    },
    python_requires=">=3.7",
)