#!/usr/bin/env python3
import os
import sys
import re
import subprocess
import argparse
import tempfile
import shutil
import random
import string
import urllib.request
import json

def generate_random_name(length=10):
    """Generates a completely random alphanumeric repository name (no prefix)."""
    return ''.join(random.choices(string.ascii_lowercase + string.digits, k=length))

def mask_url(url, token):
    """Masks the token in the URL for safe printing."""
    if token in url:
        return url.replace(token, "***")
    return url

def inject_token(url, token):
    """Injects the token into the git URL for HTTPS authentication."""
    pattern = r'^https?://([^@]+@)?'
    match = re.match(pattern, url)
    if match:
        rest = url[match.end():]
        return f"https://{token}@{rest}"
    else:
        if url.startswith('git@github.com:'):
            path = url.split('git@github.com:')[1]
            return f"https://{token}@github.com/{path}"
        return url

def load_tokens(token_file="tokens.txt"):
    """Loads tokens from the specified text file."""
    if not os.path.exists(token_file):
        print(f"Error: Token file '{token_file}' not found.")
        print(f"Please create a '{token_file}' file with one token per line.")
        return []
    
    tokens = []
    with open(token_file, "r") as f:
        for line in f:
            token = line.strip()
            if token and not token.startswith("#"):
                tokens.append(token)
    return tokens

def create_github_repo(token, repo_name):
    """Creates a public GitHub repository using the GitHub API."""
    url = "https://api.github.com/user/repos"
    payload = {
        "name": repo_name,
        "private": False
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "Python-Git-Pusher"
        },
        method="POST"
    )
    
    try:
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            return {
                "clone_url": res_data.get("clone_url"),
                "html_url": res_data.get("html_url"),
                "owner": res_data.get("owner", {}).get("login")
            }
    except Exception as e:
        error_msg = str(e)
        if hasattr(e, 'read'):
            try:
                error_msg = e.read().decode("utf-8")
                # Try to extract a clean message if JSON
                try:
                    err_json = json.loads(error_msg)
                    if "message" in err_json:
                        error_msg = err_json["message"]
                except Exception:
                    pass
            except Exception:
                pass
        print(f"Failed to create repository '{repo_name}' on GitHub: {error_msg}")
        return None

def run_git_command(args, cwd=None, mask_token=None):
    """Runs a git command and returns the stdout and stderr."""
    cmd_str = " ".join(args)
    if mask_token:
        cmd_str = cmd_str.replace(mask_token, "***")
    
    print(f"Running: {cmd_str}")
    
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        err_msg = result.stderr
        if mask_token:
            err_msg = err_msg.replace(mask_token, "***")
        print(f"Command failed with exit code {result.returncode}")
        print(f"Error output:\n{err_msg}")
        return False
    return True

def process_pushes(source_dir, tokens, dry_run=False, use_mirror=False):
    """Creates random repos and pushes the source repository to each target."""
    if not tokens:
        print("No tokens found. Please check tokens.txt.")
        return False

    print(f"\nFound {len(tokens)} tokens. Generating random repository names...")
    
    results = []
    
    for idx, token in enumerate(tokens, start=1):
        print("-" * 60)
        # 1. Generate a completely random 10-character name (no prefix)
        random_repo_name = generate_random_name(10)
        print(f"[{idx}/{len(tokens)}] Token {idx} -> Generated Repo Name: '{random_repo_name}'")
        
        target_clone_url = None
        target_html_url = None
        
        if dry_run:
            mock_owner = f"github_user_{idx}"
            target_clone_url = f"https://github.com/{mock_owner}/{random_repo_name}.git"
            target_html_url = f"https://github.com/{mock_owner}/{random_repo_name}"
            print(f"[DRY-RUN] Would create repository on GitHub: {target_html_url}")
            
            # Perform mock pushes
            authenticated_url = inject_token(target_clone_url, token)
            masked_auth_url = mask_url(authenticated_url, token)
            print(f"[DRY-RUN] Would run: git push {'--mirror' if use_mirror else '--all'} {masked_auth_url}")
            if not use_mirror:
                print(f"[DRY-RUN] Would run: git push --tags {masked_auth_url}")
                
            results.append({
                "name": random_repo_name,
                "token_index": idx,
                "success": True,
                "clone_url": target_clone_url,
                "html_url": target_html_url
            })
        else:
            # Create repository on GitHub
            print("Creating repository on GitHub...")
            repo_info = create_github_repo(token, random_repo_name)
            
            if repo_info:
                target_clone_url = repo_info["clone_url"]
                target_html_url = repo_info["html_url"]
                print(f"Created repository successfully: {target_html_url}")
                
                # Push the codebase
                authenticated_url = inject_token(target_clone_url, token)
                
                push_cmd = ["git", "push"]
                if use_mirror:
                    push_cmd.append("--mirror")
                else:
                    push_cmd.append("--all")
                push_cmd.append(authenticated_url)
                
                success = run_git_command(push_cmd, cwd=source_dir, mask_token=token)
                
                if success and not use_mirror:
                    tags_cmd = ["git", "push", "--tags", authenticated_url]
                    success = run_git_command(tags_cmd, cwd=source_dir, mask_token=token)
                
                if success:
                    print(f"Successfully pushed code to {target_clone_url}")
                    results.append({
                        "name": random_repo_name,
                        "token_index": idx,
                        "success": True,
                        "clone_url": target_clone_url,
                        "html_url": target_html_url
                    })
                else:
                    print(f"Failed to push code to {target_clone_url}")
                    results.append({
                        "name": random_repo_name,
                        "token_index": idx,
                        "success": False,
                        "clone_url": target_clone_url,
                        "html_url": target_html_url
                    })
            else:
                results.append({
                    "name": random_repo_name,
                    "token_index": idx,
                    "success": False,
                    "clone_url": None,
                    "html_url": None
                })
                
    print("-" * 60)
    success_count = sum(1 for r in results if r["success"])
    print(f"Summary: Successfully processed {success_count}/{len(tokens)} repositories.")
    
    if success_count > 0:
        print("\nSuccessfully Created and Pushed Repositories:")
        for r in results:
            if r["success"]:
                print(f"Token {r['token_index']}:")
                print(f"  Proper Repo URL: {r['clone_url']}")
                print(f"  Web Page URL:    {r['html_url']}")
                
    return success_count == len(tokens)

def main():
    parser = argparse.ArgumentParser(description="Create random repositories on GitHub for multiple tokens and push code to them.")
    parser.add_argument("--source", help="Path to local git repo or a remote repo URL. Default: current directory.")
    parser.add_argument("--tokens", default="tokens.txt", help="Path to text file containing tokens. Default: tokens.txt.")
    parser.add_argument("--dry-run", action="store_true", help="Perform a dry run (simulate creation and push without executing them).")
    parser.add_argument("--mirror", action="store_true", help="Use 'git push --mirror' instead of '--all' and '--tags'.")
    
    args = parser.parse_args()
    
    # 1. Load tokens
    tokens = load_tokens(args.tokens)
    if not tokens:
        print("Please configure tokens.txt before running.")
        sys.exit(1)
        
    # 2. Determine source repository directory
    source_path = args.source
    temp_dir = None
    
    try:
        if not source_path:
            source_path = os.getcwd()
            if not os.path.exists(os.path.join(source_path, ".git")):
                print(f"Error: Current directory '{source_path}' is not a Git repository.")
                print("Use --source <path_or_url> to specify a repository.")
                sys.exit(1)
        elif source_path.startswith("http://") or source_path.startswith("https://") or source_path.startswith("git@"):
            print(f"Cloning source repository: {source_path} ...")
            temp_dir = tempfile.mkdtemp(prefix="git_sync_")
            clone_cmd = ["git", "clone", "--bare", source_path, temp_dir]
            
            result = subprocess.run(clone_cmd, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"Failed to clone source repository:\n{result.stderr}")
                sys.exit(1)
            source_path = temp_dir
            args.mirror = True
            print("Cloned successfully. Using bare mirror mode.")
        else:
            source_path = os.path.abspath(source_path)
            if not os.path.exists(os.path.join(source_path, ".git")):
                print(f"Error: Specified source '{source_path}' is not a Git repository.")
                sys.exit(1)
                
        # 3. Perform push
        process_pushes(
            source_dir=source_path,
            tokens=tokens,
            dry_run=args.dry_run,
            use_mirror=args.mirror
        )
        
    finally:
        if temp_dir and os.path.exists(temp_dir):
            print(f"Cleaning up temporary directory: {temp_dir}")
            shutil.rmtree(temp_dir, ignore_errors=True)

if __name__ == "__main__":
    main()
