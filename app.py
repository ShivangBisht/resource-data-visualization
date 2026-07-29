"""Streamlit launcher.

Streamlit reruns this file after every widget or upload interaction.  Using a normal
`from pmo_app.app import *` statement causes the UI module to stay in Python's
module cache, which leaves a blank page on the next rerun.  `runpy.run_module`
executes the UI module afresh on every Streamlit rerun.
"""
from runpy import run_module

run_module("pmo_app.app", run_name="__main__")
