# Create the separate options repository

Do this in Cloud Shell, in `~/options_hedging`. Your previous `~/backtester` repository remains separate. The supplied `.gitignore` excludes environments, credentials, market data, acquisition outputs, archives and the compressed candidate-definition table. The research code and documentation can be committed. The original source archive plus this update retain the excluded definition table needed to reproduce this pilot.

1. Open https://github.com/new in your browser. Choose your personal account, repository name `options-volatility-hedging`, and Private. Leave README, .gitignore and license initialization off because you already have local files. Click Create repository.
2. In Cloud Shell, run:

```bash
cd ~/options_hedging
git rev-parse --show-toplevel
```

If this says `fatal: not a git repository`, that is expected before initialization. If it prints a different parent folder, stop and send the path. If it already prints your options_hedging folder, skip initialization and inspect `git status` and `git remote -v` instead.

3. For a new local repository:

```bash
git init -b main
git add .gitignore README.md requirements.txt options_hedging scripts tests docs notebooks config
git diff --cached --name-only
```

Review this file list. It should contain source, tests, documents, notebooks and the JSON request manifest. It should not contain your environment, API key, raw DBN, compressed definition CSV, or acquired quote outputs. `.gitignore` does not remove files already tracked by Git; stop if an excluded file appears.

4. Commit:

```bash
git commit -m "Add options volatility research foundations and data pilot"
```

If Git requests your author identity, configure your own name and GitHub email (or GitHub's account-specific noreply email) locally in this repository, then repeat the commit:

```bash
git config user.name "YOUR NAME"
git config user.email "YOUR GITHUB EMAIL"
```

Replace the placeholders with your values. Do not use your Databento key for any Git command.

5. The previous project used SSH authentication. On the new repository's Quick Setup page, select SSH and copy its URL. Replace `YOUR_GITHUB_USERNAME` below:

```bash
git remote add origin git@github.com:YOUR_GITHUB_USERNAME/options-volatility-hedging.git
git remote -v
git push -u origin main
```

The URL should name your new options repository. If you get `Permission denied (publickey)`, stop and send that error; we can check your existing GitHub SSH setup. If origin already exists, inspect it rather than adding another or replacing it blindly.

6. Refresh the GitHub page to confirm the uploaded source files. The Cloud Shell folder is where you run code; the GitHub repository stores committed versions. Uncommitted changes and ignored market data are not backed up by a push.

For later changes, inspect `git status`, add specific changed source files, commit with a descriptive message, and `git push`.

Source inspected: https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=linux
