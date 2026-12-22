# Personal interactive Bash customizations. Omarchy initializes before this file.

case ":$PATH:" in
*":$HOME/.local/bin:"*) ;;
*) export PATH="$HOME/.local/bin:$PATH" ;;
esac

# Load Angular CLI autocompletion.
# source <(ng completion script)

alias dev='tmuxp load laptop-dev'
alias ddev='tmuxp load laptop-docker-dev'
alias adev='tmuxp load laptop-ai-dev'
alias dadev='tmuxp load laptop-ai-docker-dev'

alias tdev='tmuxp load tablet-dev'
alias tddev='tmuxp load tablet-docker-dev'
alias tadev='tmuxp load tablet-ai-dev'
alias tdadev='tmuxp load tablet-ai-docker-dev'

alias hdev='herdr-app-space'
alias hddev='herdr-app-space --docker'

alias thdev='herdr-space'
alias thddev='herdr-space --docker'

alias edit='NVIM_APPNAME=nvim-ghoul nvim'
alias mdedit='NVIM_APPNAME=nvim-markdown nvim'

alias serve='npx live-server --host=0.0.0.0 --port=5500 --no-browser'
alias tailnet-serve='npx live-server --host="$(tailscale ip -4)" --port=5500 --no-browser'

alias edit-rc='nvim ~/.bashrc'
alias edit-my-rc='nvim ~/supplement/dotfiles/bash/.config/bash/supplement.sh'
alias rsource='source ~/.bashrc'

alias macos='~/.local/bin/macos'

alias supp='cd ~/supplement'
supplement() {
  local action=${1:-doctor}
  if (($#)); then shift; fi
  case "$action" in
    adopt|diff|stow)
      if [[ ${1:-} && $1 != -* ]]; then set -- --package "$@"; fi ;;
    setup|doctor|test|update) ;;
    *) echo 'Usage: supplement {doctor|diff|adopt|stow|setup|test|update}' >&2; return 2 ;;
  esac
  "$HOME/supplement/scripts/$action.sh" "$@"
}
