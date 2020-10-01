from setuptools import find_packages, setup

INSTALL_REQS = [
    'psycopg2-binary>=2.8.4,<3',
    'flask==1.1.1',
    'vardb_schema>=0.2.0',
    'argparse-env==0.1.0',
]

TEST_REQS = ['pytest', 'pytest-cov']

DEPLOYMENT_REQS = ['twine', 'wheel', 'm2r', 'uwsgi']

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
