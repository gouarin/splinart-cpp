# Contributing

When contributing to this repository, please first discuss the change you wish to make via issue, email, or any other method with the owners of this repository before making a change.
Please note we have a [code of conduct](CODE_OF_CONDUCT.md), please follow it in all your interactions with the project.

## Development environment setup

To set up a development environment, please follow these steps:

1. Clone the repo

   ```sh
   git clone https://github.com/gouarin/splinart-cpp
   ```

2. Install pixi
    https://github.com/prefix-dev/pixi

3. Install the dependencies
   ```bash
   pixi install
   ```

4. Develop in the pixi environment

   ```sh
   pixi shell
   ```

You can also take a look at the `pixi.toml` file, where we have already defined a few tasks to facilitate the development process.

The default environment only holds what is needed to build and run splinart-cpp. The development tools live in their own environments:

| Environment | Use | Example |
| --- | --- | --- |
| `test` | run the tests with googletest | `pixi run -e test test` |
| `lint` | pre-commit, cppcheck and clang-tidy | `pixi run -e lint pre-commit install` |
| `doc` | build the documentation with Sphinx and Doxygen | `pixi run -e doc doc` |

## Issues and feature requests

You've found a bug in the source code, a mistake in the documentation or maybe you'd like a new feature? You can help us by [submitting an issue on GitHub](https://github.com/gouarin/splinart-cpp/issues). Before you create an issue, make sure to search the issue archive -- your issue may have already been addressed!

Please try to create bug reports that are:

- _Reproducible._ Include steps to reproduce the problem.
- _Specific._ Include as much detail as possible: which version, what environment, etc.
- _Unique._ Do not duplicate existing opened issues.
- _Scoped to a Single Bug._ One bug per report.

**Even better: Submit a pull request with a fix or new feature!**

### How to submit a Pull Request

 1. Search our repository for open or closed
    [Pull Requests](https://github.com/gouarin/splinart-cpp/pulls)
    that relate to your submission. You don't want to duplicate effort.
 2. Fork the project
 3. Create your feature branch (`git checkout -b feat/amazing_feature`)
 4. Commit your changes (`git commit -m 'feat: add amazing_feature'`) splinart-cpp uses [conventional commits](https://www.conventionalcommits.org), so please follow the specification in your commit messages.
 5. Push to the branch (`git push origin feat/amazing_feature`)
 6. [Open a Pull Request](https://github.com/gouarin/splinart-cpp/compare?expand=1)
