from setuptools import find_packages
from setuptools import setup

TEST_REQS = ['pytest', 'pytest-cov']

setup(
    name='vardb_expression_api',
    version='0.0.1',
    maintainer='vardb',
    maintainer_email='vardb@bcgsc.ca',
    description='expression microservice',
    install_requires=['flask==1.1.1', 'vardb_schema>=0.2.0', 'argparse-env==0.1.0'],
    tests_require=TEST_REQS,
    packages=find_packages(),
)
