//go:build !windows

package main

import "errors"

func speaker(string) error { return errors.New("only Windows needs this") }
