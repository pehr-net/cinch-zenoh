# zenoh-pico as a static library, and the judge on it: make PICO=its source BUILT=configure.py's OUT
CFLAGS := -std=gnu11 -O2 -DZENOH_LINUX -DZENOH_COMPILER_CLANG -DZENOH_C_STANDARD=11 -DZ_BUILD_LOG=0 \
  -I $(BUILT)/include -I $(PICO)/include
OBJECTS := $(patsubst $(PICO)/%.c,$(BUILT)/%.o,$(shell cat $(BUILT)/sources))

$(BUILT)/pico-judge: conformance/pico/judge.c $(BUILT)/libzenohpico.a
	clang $(CFLAGS) -Wall -Wextra -Wno-unused-parameter $^ -o $@ -lpthread -lm

$(BUILT)/libzenohpico.a: $(OBJECTS)
	rm -f $@
	ar rcs $@ $^

$(BUILT)/%.o: $(PICO)/%.c
	@mkdir -p $(@D)
	@clang $(CFLAGS) -w -c $< -o $@
