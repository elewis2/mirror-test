from setuptools import find_packages
from setuptools import setup

setup(
    name='vdbem_api',
    version='0.0.1',
    maintainer='DAT',
    maintainer_email='elewis@bcgsc.ca',
    description='expression microservice',
    install_requires=['flask==1.1.1', 'vardb_schema>=0.2.0'],
    packages=find_packages(),
)
