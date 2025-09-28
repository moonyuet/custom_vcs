import os
import json
import hashlib
import shutil
import socket
import threading
import requests
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
import tempfile

class EnhancedVCS:
    def __init__(self, repo_path="."):
        self.repo_path = Path(repo_path).absolute()
        self.vcs_dir = self.repo_path / ".exp_vcs"
        self.objects_dir = self.vcs_dir / "objects"
        self.refs_dir = self.vcs_dir / "refs"
        self.head_file = self.vcs_dir / "HEAD"
        self.config_file = self.vcs_dir / "config"
        self.remote_dir = self.vcs_dir / "remotes"
        
        # Load configuration
        self.config = self._load_config()
        
        if not self.vcs_dir.exists():
            self._init_repo()
    
    def _load_config(self):
        """Load configuration from file"""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                return {}
        return {}
    
    def _save_config(self):
        """Save configuration to file"""
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.config, f, indent=2)
        except IOError as e:
            raise VCSException(f"Failed to save configuration: {e}")
    
    def _init_repo(self):
        """Initialize a new repository"""
        try:
            self.vcs_dir.mkdir()
            self.objects_dir.mkdir()
            self.refs_dir.mkdir()
            self.remote_dir.mkdir(exist_ok=True)
            
            # Create initial commit
            initial_commit = {
                "message": "Initial commit",
                "author": os.getenv("USER", "unknown"),
                "timestamp": datetime.now().isoformat(),
                "tree": {},
                "parent": None
            }
            
            commit_hash = self._store_object(initial_commit)
            
            # Create main branch
            with open(self.refs_dir / "main", "w") as f:
                f.write(commit_hash)
            
            # Set HEAD to main
            with open(self.head_file, "w") as f:
                f.write("ref: refs/main")
            
            # Initialize config
            self.config = {
                "core": {
                    "repositoryformatversion": "0",
                    "filemode": "true",
                    "bare": "false"
                },
                "remote": {}
            }
            self._save_config()
            
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to initialize repository: {e}")
    
    def _get_hash(self, data):
        """Generate SHA-1 hash for data"""
        if isinstance(data, (dict, list)):
            data = json.dumps(data, sort_keys=True)
        return hashlib.sha1(data.encode()).hexdigest()
    
    def _store_object(self, data):
        """Store object in objects directory with error handling"""
        try:
            if isinstance(data, (dict, list)):
                data_str = json.dumps(data, sort_keys=True)
            else:
                data_str = str(data)
            
            obj_hash = self._get_hash(data_str)
            obj_path = self.objects_dir / obj_hash
            
            # Create directory if it doesn't exist
            obj_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(obj_path, "w") as f:
                f.write(data_str)
            
            return obj_hash
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to store object: {e}")
    
    def _get_object(self, obj_hash):
        """Retrieve object from objects directory with error handling"""
        try:
            obj_path = self.objects_dir / obj_hash
            if not obj_path.exists():
                return None
            
            with open(obj_path, "r") as f:
                content = f.read()
            
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                return content
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to retrieve object {obj_hash}: {e}")
    
    def _get_current_branch(self):
        """Get current branch name with error handling"""
        try:
            if not self.head_file.exists():
                return None
                
            with open(self.head_file, "r") as f:
                head_ref = f.read().strip()
            
            if head_ref.startswith("ref: "):
                return head_ref.split("/")[-1]
            else:
                # Detached HEAD state
                return None
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to get current branch: {e}")
    
    def _get_head_commit(self):
        """Get current HEAD commit hash with error handling"""
        branch = self._get_current_branch()
        if branch is None:
            # Detached HEAD - read commit directly
            try:
                with open(self.head_file, "r") as f:
                    return f.read().strip()
            except (IOError, OSError) as e:
                raise VCSException(f"Failed to read HEAD: {e}")
        
        branch_file = self.refs_dir / branch
        
        try:
            if branch_file.exists():
                with open(branch_file, "r") as f:
                    return f.read().strip()
            return None
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to read branch {branch}: {e}")
    
    def _set_head_commit(self, commit_hash, branch=None):
        """Set HEAD to a specific commit"""
        try:
            if branch:
                # Update branch reference
                branch_file = self.refs_dir / branch
                with open(branch_file, "w") as f:
                    f.write(commit_hash)
                
                # Update HEAD to point to branch
                with open(self.head_file, "w") as f:
                    f.write(f"ref: refs/{branch}")
            else:
                # Detached HEAD
                with open(self.head_file, "w") as f:
                    f.write(commit_hash)
        except (IOError, OSError) as e:
            raise VCSException(f"Failed to set HEAD: {e}")
    
    def _pattern_to_regex(self, pattern):
        """Convert fnmatch pattern to regex pattern"""
        # Escape regex special characters first
        pattern = re.escape(pattern)
        # Replace fnmatch wildcards with regex equivalents
        pattern = pattern.replace(r'\*', '.*').replace(r'\?', '.')
        # Anchor at beginning and end
        return f'^{pattern}$'
    
    def _matches_pattern(self, filename, pattern):
        """Check if filename matches pattern using regex"""
        try:
            regex_pattern = self._pattern_to_regex(pattern)
            return re.match(regex_pattern, filename) is not None
        except re.error:
            # Fallback to simple string matching if regex fails
            return pattern == filename
    
    def _scan_directory(self, directory=None, ignore_patterns=None):
        """Scan directory and create file tree with ignore patterns using regex"""
        if directory is None:
            directory = self.repo_path
        
        if ignore_patterns is None:
            ignore_patterns = ['.simplevcs']
        
        tree = {}
        for item in directory.iterdir():
            # Check ignore patterns using regex
            if any(self._matches_pattern(item.name, pattern) for pattern in ignore_patterns):
                continue
            
            rel_path = str(item.relative_to(self.repo_path))
            
            if item.is_file():
                try:
                    with open(item, "rb") as f:
                        content = f.read()
                    tree[rel_path] = {
                        "type": "file",
                        "hash": self._get_hash(content),
                        "content": content.decode('utf-8', errors='ignore')
                    }
                except (IOError, OSError) as e:
                    print(f"Warning: Could not read file {item}: {e}")
            elif item.is_dir():
                sub_tree = self._scan_directory(item, ignore_patterns)
                if sub_tree:  # Only add directory if it has contents
                    tree[rel_path] = {
                        "type": "dir",
                        "content": sub_tree
                    }
        return tree
    
    def _restore_tree(self, tree, base_path=None):
        """Restore files from tree structure with error handling"""
        if base_path is None:
            base_path = self.repo_path
        
        for name, item in tree.items():
            item_path = base_path / name
            
            if item["type"] == "file":
                try:
                    item_path.parent.mkdir(parents=True, exist_ok=True)
                    with open(item_path, "w") as f:
                        f.write(item["content"])
                except (IOError, OSError) as e:
                    raise VCSException(f"Failed to restore file {item_path}: {e}")
            elif item["type"] == "dir":
                try:
                    item_path.mkdir(exist_ok=True)
                    self._restore_tree(item["content"], item_path)
                except (IOError, OSError) as e:
                    raise VCSException(f"Failed to create directory {item_path}: {e}")
    
    def _find_common_ancestor(self, commit1, commit2):
        """Find common ancestor of two commits"""
        visited = set()
        
        # Traverse commit1's ancestors
        current = commit1
        while current:
            visited.add(current)
            commit_data = self._get_object(current)
            current = commit_data.get("parent") if commit_data else None
        
        # Traverse commit2's ancestors to find common one
        current = commit2
        while current:
            if current in visited:
                return current
            commit_data = self._get_object(current)
            current = commit_data.get("parent") if commit_data else None
        
        return None
    
    def _three_way_merge(self, base_tree, current_tree, other_tree):
        """Perform three-way merge between trees"""
        merged_tree = {}
        conflicts = []
        
        all_files = set(base_tree.keys()) | set(current_tree.keys()) | set(other_tree.keys())
        
        for file in all_files:
            base_version = base_tree.get(file) if base_tree else None
            current_version = current_tree.get(file)
            other_version = other_tree.get(file)
            
            # If files are identical in current and other, no conflict
            if current_version == other_version:
                merged_tree[file] = current_version if current_version else other_version
            # If one branch modified and other didn't, take the modification
            elif base_version == current_version and current_version != other_version:
                merged_tree[file] = other_version
            elif base_version == other_version and current_version != other_version:
                merged_tree[file] = current_version
            # If both modified in different ways, conflict
            elif current_version != other_version:
                conflicts.append(file)
                # Create conflict marker file
                if current_version and other_version and current_version.get("type") == "file" and other_version.get("type") == "file":
                    conflict_content = f"<<<<<<< Current\n{current_version['content']}\n=======\n{other_version['content']}\n>>>>>>> Other\n"
                    merged_tree[file] = {
                        "type": "file",
                        "hash": self._get_hash(conflict_content),
                        "content": conflict_content
                    }
                else:
                    # For directories or missing files, keep current version
                    merged_tree[file] = current_version
        
        return merged_tree, conflicts
    
    def status(self):
        """Show working directory status with detailed information"""
        try:
            head_commit_hash = self._get_head_commit()
            
            if not head_commit_hash:
                print("No commits yet")
                return
            
            head_commit = self._get_object(head_commit_hash)
            head_tree_hash = head_commit.get("tree", {})
            head_tree = self._get_object(head_tree_hash) if head_tree_hash else {}
            
            current_tree = self._scan_directory()
            
            staged = {}
            unstaged = {}
            untracked = {}
            
            # Compare with HEAD
            for file_path, current_file in current_tree.items():
                head_file = head_tree.get(file_path) if head_tree else None
                
                if not head_file:
                    untracked[file_path] = current_file
                elif head_file.get("hash") != current_file.get("hash"):
                    unstaged[file_path] = current_file
            
            # Also check for deleted files
            if head_tree:
                for file_path in head_tree:
                    if file_path not in current_tree:
                        unstaged[file_path] = {"type": "deleted"}
            
            # Print status
            branch = self._get_current_branch()
            if branch:
                print(f"On branch {branch}")
            else:
                print("HEAD detached")
            
            if staged:
                print("\nChanges to be committed:")
                for file in staged:
                    print(f"  modified: {file}")
            
            if unstaged:
                print("\nChanges not staged for commit:")
                for file, info in unstaged.items():
                    if info.get("type") == "deleted":
                        print(f"  deleted:  {file}")
                    else:
                        print(f"  modified: {file}")
            
            if untracked:
                print("\nUntracked files:")
                for file in untracked:
                    print(f"  {file}")
            
            if not staged and not unstaged and not untracked:
                print("Nothing to commit, working tree clean")
                
        except VCSException as e:
            print(f"Error: {e}")
    
    def commit(self, message, allow_empty=False):
        """Create a new commit with validation"""
        try:
            current_tree = self._scan_directory()
            parent_commit = self._get_head_commit()
            
            # Check if there are changes
            if not allow_empty and parent_commit:
                parent_commit_data = self._get_object(parent_commit)
                parent_tree = self._get_object(parent_commit_data.get("tree", {}))
                
                if parent_tree == current_tree:
                    print("No changes to commit")
                    return None
            
            commit_data = {
                "message": message,
                "author": os.getenv("USER", "unknown"),
                "timestamp": datetime.now().isoformat(),
                "tree": self._store_object(current_tree),
                "parent": parent_commit
            }
            
            commit_hash = self._store_object(commit_data)
            
            # Update current branch reference
            branch = self._get_current_branch()
            if branch:
                self._set_head_commit(commit_hash, branch)
            else:
                self._set_head_commit(commit_hash)
            
            print(f"Committed {commit_hash[:8]}: {message}")
            return commit_hash
            
        except VCSException as e:
            print(f"Error: {e}")
            return None
    
    def log(self, limit=20, oneline=False):
        """Show commit history with formatting options"""
        try:
            current_commit = self._get_head_commit()
            count = 0
            
            while current_commit and count < limit:
                commit_data = self._get_object(current_commit)
                if not commit_data:
                    break
                
                if oneline:
                    print(f"{current_commit[:8]} {commit_data['message']}")
                else:
                    print(f"commit {current_commit}")
                    print(f"Author: {commit_data['author']}")
                    print(f"Date:   {commit_data['timestamp']}")
                    print()
                    print(f"    {commit_data['message']}")
                    print()
                
                current_commit = commit_data["parent"]
                count += 1
                
        except VCSException as e:
            print(f"Error: {e}")
    
    def checkout(self, target):
        """Checkout a specific commit or branch with safety checks"""
        try:
            # Check if target is a branch
            branch_path = self.refs_dir / target
            if branch_path.exists():
                with open(branch_path, "r") as f:
                    commit_hash = f.read().strip()
                branch = target
            else:
                # Assume target is a commit hash
                commit_hash = target
                if not self._get_object(commit_hash):
                    raise VCSException(f"Invalid commit or branch: {target}")
                branch = None
            
            # Get the commit data
            commit_data = self._get_object(commit_hash)
            if not commit_data:
                raise VCSException(f"Commit {commit_hash} not found")
            
            # Get the tree
            tree_data = self._get_object(commit_data["tree"])
            if not tree_data:
                raise VCSException(f"Tree for commit {commit_hash} not found")
            
            # Check for uncommitted changes
            current_tree = self._scan_directory()
            head_commit = self._get_head_commit()
            if head_commit:
                head_commit_data = self._get_object(head_commit)
                head_tree = self._get_object(head_commit_data["tree"]) if head_commit_data else {}
                if current_tree != head_tree:
                    response = input("You have uncommitted changes. Continue? (y/N): ")
                    if response.lower() != 'y':
                        print("Checkout aborted")
                        return
            
            # Restore files
            self._restore_tree(tree_data)
            
            # Update HEAD
            if branch:
                self._set_head_commit(commit_hash, branch)
                print(f"Switched to branch '{branch}'")
            else:
                self._set_head_commit(commit_hash)
                print(f"HEAD is now at {commit_hash[:8]}")
                
        except VCSException as e:
            print(f"Error: {e}")
    
    def branch(self, branch_name):
        """Create a new branch"""
        try:
            branch_path = self.refs_dir / branch_name
            if branch_path.exists():
                raise VCSException(f"Branch {branch_name} already exists")
            
            current_commit = self._get_head_commit()
            with open(branch_path, "w") as f:
                f.write(current_commit)
            
            print(f"Created branch {branch_name}")
            
        except VCSException as e:
            print(f"Error: {e}")
    
    def remove_branch(self, branch_name, force=False):
        """Remove a branch"""
        try:
            # Cannot remove current branch
            current_branch = self._get_current_branch()
            if current_branch == branch_name:
                raise VCSException(f"Cannot remove current branch '{branch_name}'")
            
            branch_path = self.refs_dir / branch_name
            if not branch_path.exists():
                raise VCSException(f"Branch {branch_name} not found")
            
            # Check if branch has been merged (simplified check)
            if not force:
                branch_commit = self._get_head_commit_for_branch(branch_name)
                current_commit = self._get_head_commit()
                
                # Check if branch commit is reachable from current commit
                is_merged = self._is_commit_reachable(branch_commit, current_commit)
                
                if not is_merged:
                    response = input(f"Branch '{branch_name}' has not been fully merged. Remove anyway? (y/N): ")
                    if response.lower() != 'y':
                        print("Branch removal aborted")
                        return
            
            # Remove the branch
            branch_path.unlink()
            print(f"Removed branch {branch_name}")
            
        except VCSException as e:
            print(f"Error: {e}")
    
    def _get_head_commit_for_branch(self, branch_name):
        """Get the HEAD commit for a specific branch"""
        branch_path = self.refs_dir / branch_name
        if branch_path.exists():
            with open(branch_path, "r") as f:
                return f.read().strip()
        return None
    
    def _is_commit_reachable(self, target_commit, from_commit):
        """Check if a commit is reachable from another commit"""
        visited = set()
        queue = [from_commit]
        
        while queue:
            current_commit = queue.pop(0)
            if current_commit in visited:
                continue
                
            visited.add(current_commit)
            
            if current_commit == target_commit:
                return True
                
            commit_data = self._get_object(current_commit)
            if commit_data and commit_data.get("parent"):
                parent = commit_data["parent"]
                if parent:
                    queue.append(parent)
        
        return False
    
    def merge(self, source_branch, remove_source=False):
        """Merge another branch with option to remove source branch after successful merge"""
        try:
            # Get current branch and commit
            current_branch = self._get_current_branch()
            if not current_branch:
                raise VCSException("Cannot merge in detached HEAD state")
            
            current_commit = self._get_head_commit()
            current_commit_data = self._get_object(current_commit)
            current_tree = self._get_object(current_commit_data["tree"]) if current_commit_data else {}
            
            # Get source branch commit
            source_branch_path = self.refs_dir / source_branch
            if not source_branch_path.exists():
                raise VCSException(f"Branch {source_branch} not found")
            
            with open(source_branch_path, "r") as f:
                source_commit = f.read().strip()
            
            source_commit_data = self._get_object(source_commit)
            source_tree = self._get_object(source_commit_data["tree"]) if source_commit_data else {}
            
            # Find common ancestor
            common_ancestor = self._find_common_ancestor(current_commit, source_commit)
            if not common_ancestor:
                raise VCSException("No common ancestor found")
            
            common_commit_data = self._get_object(common_ancestor)
            base_tree = self._get_object(common_commit_data["tree"]) if common_commit_data else {}
            
            # Perform three-way merge
            merged_tree, conflicts = self._three_way_merge(base_tree, current_tree, source_tree)
            
            if conflicts:
                print("Merge conflicts detected:")
                for conflict in conflicts:
                    print(f"  {conflict}")
                print("Please resolve conflicts and commit the result")
                
                # Write merged tree to working directory
                self._restore_tree(merged_tree)
                
                # Create a merge commit message
                merge_commit_msg = f"Merge branch '{source_branch}' into {current_branch}\n\nConflicts:\n" + "\n".join(f"  {c}" for c in conflicts)
                
                # Store the merge state
                merge_head_file = self.vcs_dir / "MERGE_HEAD"
                with open(merge_head_file, "w") as f:
                    f.write(source_commit)
                
                merge_msg_file = self.vcs_dir / "MERGE_MSG"
                with open(merge_msg_file, "w") as f:
                    f.write(merge_commit_msg)
                    
            else:
                # No conflicts, complete the merge
                print(f"Merge made by recursive strategy")
                
                # Update working directory
                self._restore_tree(merged_tree)
                
                # Create merge commit
                merge_commit_data = {
                    "message": f"Merge branch '{source_branch}' into {current_branch}",
                    "author": os.getenv("USER", "unknown"),
                    "timestamp": datetime.now().isoformat(),
                    "tree": self._store_object(merged_tree),
                    "parent": f"{current_commit} {source_commit}"
                }
                
                merge_commit_hash = self._store_object(merge_commit_data)
                self._set_head_commit(merge_commit_hash, current_branch)
                
                # Remove source branch if requested and if we're merging into develop
                if remove_source and current_branch == "develop":
                    self.remove_branch(source_branch, force=True)
                    print(f"Removed branch '{source_branch}' after successful merge into develop")
                
        except VCSException as e:
            print(f"Error: {e}")
    
    def add_remote(self, name, url):
        """Add a remote repository"""
        try:
            if "remote" not in self.config:
                self.config["remote"] = {}
            
            self.config["remote"][name] = {"url": url}
            self._save_config()
            
            print(f"Remote '{name}' added")
            
        except VCSException as e:
            print(f"Error: {e}")
    
    def remove_remote(self, name):
        """Remove a remote repository"""
        try:
            if "remote" in self.config and name in self.config["remote"]:
                del self.config["remote"][name]
                self._save_config()
                print(f"Remote '{name}' removed")
            else:
                raise VCSException(f"Remote '{name}' not found")
                
        except VCSException as e:
            print(f"Error: {e}")
    
    def push(self, remote_name, branch=None):
        """Push changes to a remote repository"""
        try:
            if "remote" not in self.config or remote_name not in self.config["remote"]:
                raise VCSException(f"Remote '{remote_name}' not found")
            
            remote_url = self.config["remote"][remote_name]["url"]
            
            if not branch:
                branch = self._get_current_branch()
                if not branch:
                    raise VCSException("Not on any branch")
            
            # Get current commit
            current_commit = self._get_head_commit()
            
            # Prepare data to send
            push_data = {
                "action": "push",
                "branch": branch,
                "commit": current_commit,
                "objects": self._get_objects_to_send(current_commit)
            }
            
            # Send to remote (simplified - in reality would use proper protocol)
            if remote_url.startswith("http"):
                response = requests.post(f"{remote_url}/push", json=push_data)
                if response.status_code == 200:
                    print(f"Pushed to {remote_name}/{branch}")
                else:
                    raise VCSException(f"Push failed: {response.text}")
            else:
                # Local path
                remote_path = Path(remote_url)
                if remote_path.exists() and (remote_path / ".simplevcs").exists():
                    # Copy objects to remote
                    remote_objects_dir = remote_path / ".simplevcs" / "objects"
                    for obj_hash, obj_content in push_data["objects"].items():
                        obj_path = remote_objects_dir / obj_hash
                        obj_path.parent.mkdir(parents=True, exist_ok=True)
                        with open(obj_path, "w") as f:
                            f.write(obj_content)
                    
                    # Update remote branch
                    remote_refs_dir = remote_path / ".simplevcs" / "refs"
                    branch_file = remote_refs_dir / branch
                    branch_file.parent.mkdir(parents=True, exist_ok=True)
                    with open(branch_file, "w") as f:
                        f.write(current_commit)
                    
                    print(f"Pushed to {remote_name}/{branch}")
                else:
                    raise VCSException(f"Invalid remote repository: {remote_url}")
                    
        except (VCSException, requests.RequestException, IOError) as e:
            print(f"Error: {e}")
    
    def fetch(self, remote_name):
        """Fetch changes from a remote repository"""
        try:
            if "remote" not in self.config or remote_name not in self.config["remote"]:
                raise VCSException(f"Remote '{remote_name}' not found")
            
            remote_url = self.config["remote"][remote_name]["url"]
            
            # Get data from remote (simplified)
            if remote_url.startswith("http"):
                response = requests.get(f"{remote_url}/fetch")
                if response.status_code == 200:
                    fetch_data = response.json()
                    self._process_fetched_objects(fetch_data)
                    print(f"Fetched from {remote_name}")
                else:
                    raise VCSException(f"Fetch failed: {response.text}")
            else:
                # Local path
                remote_path = Path(remote_url)
                if remote_path.exists() and (remote_path / ".simplevcs").exists():
                    # Copy objects from remote
                    remote_objects_dir = remote_path / ".simplevcs" / "objects"
                    remote_refs_dir = remote_path / ".simplevcs" / "refs"
                    
                    # Get all remote branches
                    for branch_file in remote_refs_dir.iterdir():
                        if branch_file.is_file():
                            with open(branch_file, "r") as f:
                                commit_hash = f.read().strip()
                            
                            # Copy all objects for this branch
                            self._copy_objects_from_commit(remote_objects_dir, commit_hash)
                            
                            # Create remote tracking branch
                            remote_branch_name = f"{remote_name}/{branch_file.name}"
                            remote_branch_path = self.refs_dir / remote_branch_name
                            with open(remote_branch_path, "w") as f:
                                f.write(commit_hash)
                    
                    print(f"Fetched from {remote_name}")
                else:
                    raise VCSException(f"Invalid remote repository: {remote_url}")
                    
        except (VCSException, requests.RequestException, IOError) as e:
            print(f"Error: {e}")
    
    def _get_objects_to_send(self, commit_hash):
        """Get all objects needed for a commit and its history"""
        objects = {}
        visited = set()
        
        queue = [commit_hash]
        while queue:
            current_hash = queue.pop(0)
            if current_hash in visited:
                continue
                
            visited.add(current_hash)
            
            # Get the object
            obj = self._get_object(current_hash)
            if obj:
                objects[current_hash] = json.dumps(obj) if isinstance(obj, (dict, list)) else str(obj)
                
                # If it's a commit, add its tree and parent
                if isinstance(obj, dict) and "tree" in obj:
                    tree_hash = obj["tree"]
                    if tree_hash and tree_hash not in visited:
                        queue.append(tree_hash)
                    
                    # Add tree objects
                    tree_obj = self._get_object(tree_hash)
                    if tree_obj:
                        objects[tree_hash] = json.dumps(tree_obj)
                        
                        # Recursively add file contents
                        for file_info in tree_obj.values():
                            if isinstance(file_info, dict) and "hash" in file_info:
                                file_hash = file_info["hash"]
                                if file_hash and file_hash not in visited:
                                    file_obj = self._get_object(file_hash)
                                    if file_obj:
                                        objects[file_hash] = file_obj
                                        visited.add(file_hash)
                
                # Add parent commit
                if isinstance(obj, dict) and "parent" in obj and obj["parent"]:
                    parent_hash = obj["parent"]
                    if parent_hash and parent_hash not in visited:
                        queue.append(parent_hash)
        
        return objects
    
    def _copy_objects_from_commit(self, remote_objects_dir, commit_hash):
        """Copy objects from a remote commit to local repository"""
        queue = [commit_hash]
        visited = set()
        
        while queue:
            current_hash = queue.pop(0)
            if current_hash in visited:
                continue
                
            visited.add(current_hash)
            
            # Check if we already have this object
            local_obj_path = self.objects_dir / current_hash
            if not local_obj_path.exists():
                # Copy from remote
                remote_obj_path = remote_objects_dir / current_hash
                if remote_obj_path.exists():
                    with open(remote_obj_path, "r") as f:
                        content = f.read()
                    
                    # Store locally
                    with open(local_obj_path, "w") as f:
                        f.write(content)
                    
                    # If it's a commit, add its tree and parent to queue
                    try:
                        obj_data = json.loads(content)
                        if isinstance(obj_data, dict):
                            if "tree" in obj_data:
                                tree_hash = obj_data["tree"]
                                if tree_hash and tree_hash not in visited:
                                    queue.append(tree_hash)
                            
                            if "parent" in obj_data and obj_data["parent"]:
                                parent_hash = obj_data["parent"]
                                if parent_hash and parent_hash not in visited:
                                    queue.append(parent_hash)
                    except json.JSONDecodeError:
                        pass  # Not a JSON object, just file content
        
    def _process_fetched_objects(self, fetch_data):
        """Process objects fetched from remote"""
        for obj_hash, obj_content in fetch_data.get("objects", {}).items():
            obj_path = self.objects_dir / obj_hash
            if not obj_path.exists():
                with open(obj_path, "w") as f:
                    f.write(obj_content)
        
        # Update remote tracking branches
        for branch, commit_hash in fetch_data.get("branches", {}).items():
            remote_branch_path = self.refs_dir / branch
            with open(remote_branch_path, "w") as f:
                f.write(commit_hash)


class VCSException(Exception):
    """Custom exception for VCS errors"""
    pass