from setuptools import find_packages
from setuptools import setup

INSTALL_REQS = ['flask==1.1.1', 'vardb_schema>=0.2.0', 'argparse-env==0.1.0']

# Dependencies required only for running tests
TEST_REQS = ['pytest', 'pytest-cov']

# Dependencies required for deploying to an index server
DEPLOYMENT_REQS = ['twine', 'wheel', 'm2r']

DEVELOPMENT_REQS = ['black', 'flake8']

setup(
    name='vardb_expression_api',
    version='0.0.1',
    maintainer='vardb',
    maintainer_email='vardb@bcgsc.ca',
    description='expression microservice',
    install_requires=INSTALL_REQS,
    extras_require={
        'dev': TEST_REQS + DEPLOYMENT_REQS + DEVELOPMENT_REQS,
        'test': TEST_REQS,
        'deploy': DEPLOYMENT_REQS,
    },
    tests_require=TEST_REQS,
    packages=find_packages(),
)
