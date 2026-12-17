#!/bin/bash

sudo apt-get install gsl-bin libgsl-dev libgsl-dbg swig build-essential -y

python -m pip install --upgrade pip wheel
python -m pip install pygsl
